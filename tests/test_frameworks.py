"""Framework verification readers: one synthetic repo per framework, a negative case, an Artemis smoke test."""

import json
import subprocess
from pathlib import Path

import pytest

from faultline import frameworks

ARTEMIS = Path.home() / ".cache" / "faultline" / "trees" / "artemis@d8fc4519563d"


def _repo(tmp_path: Path, files: dict[str, str]) -> list[str]:
    for rel, text in files.items():
        p = tmp_path / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text)
    return sorted(files)


def _detect(tmp_path, files):
    return {d["framework"]: d for d in frameworks.detect(tmp_path, _repo(tmp_path, files))}


def _roles(d):
    return {r["name"]: r for r in d["roles"]}


def test_spring_profiles(tmp_path):
    res = _detect(tmp_path, {
        "build.gradle": 'plugins { id "org.springframework.boot" version "3" }\n',
        "src/main/java/shop/ShopApp.java": "@SpringBootApplication\npublic class ShopApp {}\n",
        "src/main/java/shop/Constants.java":
            'class Constants {\n  public static final String PROFILE_CORE = "core";\n'
            '  public static final String PROFILE_AGENT = "agent";\n'
            '  public static final String PROFILE_WORKER = "worker";\n'
            '  public static final String PROFILE_SCHED = "scheduling";\n}\n',
        "src/main/java/shop/order/OrderService.java": "@Service\n@Profile(PROFILE_CORE)\npublic class OrderService {}\n",
        "src/main/java/shop/order/OrderRepo.java": "@Profile(PROFILE_CORE)\npublic interface OrderRepo {}\n",
        "src/main/java/shop/order/Jobs.java": '@Profile(PROFILE_CORE + " & " + PROFILE_SCHED)\npublic class Jobs {\n'
                                             '  @Profile("dev")\n  public void m() {}\n}\n',
        "src/main/java/shop/agent/Runner.java": "@Profile({ PROFILE_AGENT })\npublic class Runner {}\n",
        "src/main/java/shop/worker/Worker.java":
            '@Configuration\n@Import({ A.class, B.class })\n@Profile(PROFILE_WORKER + " & !" + PROFILE_CORE)\n'
            "@EnableX({ C.class })\npublic class Worker {}\n",
        "deploy/prod.env": "SPRING_PROFILES_ACTIVE='prod,core,scheduling'\n",
        "deploy/agent.env": 'SPRING_PROFILES_ACTIVE="prod,agent"\n',
        "deploy/compose.yml": "services:\n  app:\n    environment:\n      SPRING_PROFILES_ACTIVE: core,prod\n",
    })
    sp = res["spring"]
    assert "build.gradle" in sp["evidence"]
    r = _roles(sp)
    assert set(r) == {"agent", "core", "scheduling", "worker"}          # 'dev' is an environment profile, method-level
    assert r["core"]["kind"] == "process" and r["core"]["deployed_alone"] is True
    assert r["agent"]["kind"] == "process" and r["agent"]["deployed_alone"] is True
    assert r["agent"]["code"] == ["src/main/java/shop/agent"]
    assert r["worker"]["kind"] == "process" and r["worker"]["deployed_alone"] is None   # gated against core
    assert r["scheduling"]["kind"] == "switch" and r["scheduling"]["deployed_alone"] is False
    assert r["core"]["code"] == ["src/main/java/shop/order"]


def test_rails(tmp_path):
    r = _roles(_detect(tmp_path, {
        "Gemfile": 'source "https://rubygems.org"\ngem "rails", "~> 7.1"\ngem "sidekiq"\ngem "whenever"\n',
        "config/application.rb": "module Shop\n  class Application < Rails::Application\n  end\nend\n",
        "config.ru": "run Rails.application\n",
        "app/controllers/orders_controller.rb": "class OrdersController; end\n",
        "app/workers/mailer_worker.rb": "class MailerWorker\n  include Sidekiq::Job\nend\n",
        "config/schedule.rb": "every 1.day { runner 'X.y' }\n",
        "lib/tasks/cleanup.rake": "task :cleanup do end\n",
        "Procfile": "web: bundle exec puma -C config/puma.rb\nworker: bundle exec sidekiq\nrelease: rails db:migrate\n"
                    "mailroom: bundle exec mail_room\n",
    })["rails"])
    assert r["web"]["kind"] == "process" and r["web"]["deployed_alone"] is True
    assert r["web"]["code"] == ["app/controllers"]
    assert r["sidekiq"]["deployed_alone"] is True and r["sidekiq"]["code"] == ["app/workers"]
    assert r["cron"]["kind"] == "process"
    assert r["cli"]["code"] == ["lib/tasks"]
    assert r["mailroom"]["deployed_alone"] is True                       # unknown Procfile type keeps its own role
    assert "release" not in r and "worker" not in r                     # worker matched to sidekiq


def test_django_celery(tmp_path):
    r = _roles(_detect(tmp_path, {
        "manage.py": "import django\nos.environ.setdefault('DJANGO_SETTINGS_MODULE', 'shop.settings')\n",
        "shop/settings/__init__.py": "",
        "shop/settings/base.py": "INSTALLED_APPS = ['orders']\n",
        "shop/settings/prod.py": "from .base import *\nDEBUG = False\n",
        "shop/wsgi.py": "from django.core.wsgi import get_wsgi_application\napplication = get_wsgi_application()\n",
        "shop/celery.py": "from celery import Celery\napp = Celery('shop')\napp.conf.beat_schedule = {}\n",
        "orders/tasks.py": "from celery import shared_task\n@shared_task\ndef send(): pass\n",
        "orders/management/commands/import_orders.py": "class Command(BaseCommand): pass\n",
        "docker-compose.yml": "services:\n  web:\n    command: gunicorn shop.wsgi\n  worker:\n    command: celery -A shop worker -l info\n",
    })["django"])
    assert r["web"]["deployed_alone"] is True and r["web"]["code"] == ["shop"]
    assert r["celery-worker"]["kind"] == "process" and r["celery-worker"]["deployed_alone"] is True
    assert r["celery-worker"]["code"] == ["orders"]
    assert r["celery-beat"]["kind"] == "process" and r["celery-beat"]["deployed_alone"] is None
    assert r["cli"]["code"] == ["orders/management/commands"]
    assert r["settings:prod"]["kind"] == "switch"


def test_laravel(tmp_path):
    r = _roles(_detect(tmp_path, {
        "composer.json": json.dumps({"require": {"laravel/framework": "^11.0", "laravel/horizon": "^5"}}),
        "artisan": "#!/usr/bin/env php\n",
        "public/index.php": "<?php\n",
        "app/Http/Controllers/OrderController.php": "<?php class OrderController {}\n",
        "app/Jobs/SendMail.php": "<?php\nclass SendMail implements ShouldQueue {}\n",
        "routes/console.php": "<?php\nSchedule::command('reports')->daily();\n",
        "app/Console/Commands/Import.php": "<?php class Import extends Command {}\n",
        "supervisor/worker.conf": "[program:w]\ncommand=php artisan queue:work --tries=3\n",
    })["laravel"])
    assert r["web"]["code"] == ["app/Http"]
    assert r["queue-worker"]["deployed_alone"] is True and r["queue-worker"]["code"] == ["app/Jobs"]
    assert r["scheduler"]["kind"] == "process" and r["scheduler"]["deployed_alone"] is None
    assert r["horizon"]["kind"] == "process"
    assert r["cli"]["kind"] == "process"


def test_symfony(tmp_path):
    r = _roles(_detect(tmp_path, {
        "composer.json": json.dumps({"require": {"symfony/framework-bundle": "^7.0"}}),
        "public/index.php": "<?php\n",
        "src/MessageHandler/SendHandler.php": "<?php\n#[AsMessageHandler]\nclass SendHandler {}\n",
        "src/Command/ImportCommand.php": "<?php\n#[AsCommand(name: 'app:import')]\nclass ImportCommand extends Command {}\n",
        "Dockerfile": "FROM php\nCMD [\"php\", \"bin/console\", \"messenger:consume\", \"async\"]\n",
    })["symfony"])
    assert r["web"]["code"] == ["src"]
    assert r["messenger-worker"]["deployed_alone"] is True
    assert r["cli"]["code"] == ["src/Command"]


def test_nextcloud(tmp_path):
    r = _roles(_detect(tmp_path, {
        "cron.php": "<?php\n",
        "occ": "#!/usr/bin/env php\n",
        "index.php": "<?php\n",
        "remote.php": "<?php\n",
        "apps/files/appinfo/info.xml": "<?xml version='1.0'?>\n<info>\n<id>files</id>\n<background-jobs>\n"
                                       "<job>OCA\\Files\\BackgroundJob\\Scan</job>\n</background-jobs>\n<commands>\n"
                                       "<command>OCA\\Files\\Command\\Scan</command>\n</commands>\n"
                                       "<dependencies><nextcloud min-version='30'/></dependencies>\n</info>\n",
        "apps/files/lib/BackgroundJob/Scan.php": "<?php\nuse OCP\\BackgroundJob\\TimedJob;\nclass Scan extends TimedJob {}\n",
        "apps/files/lib/Command/Scan.php": "<?php\nuse Symfony\\Component\\Console\\Command\\Command;\nclass Scan extends Base {}\n",
        "crontab": "*/5 * * * * php -f /var/www/nextcloud/cron.php\n",
    })["nextcloud"])
    assert r["cron"]["kind"] == "process" and r["cron"]["deployed_alone"] is True
    assert "apps/files/lib/BackgroundJob" in r["cron"]["code"]
    assert r["occ"]["kind"] == "process"
    assert r["app:files"]["kind"] == "switch" and r["app:files"]["code"] == ["apps/files"]
    assert r["web"]["kind"] == "process"


def test_nestjs_microservice(tmp_path):
    res = _detect(tmp_path, {
        "package.json": json.dumps({"dependencies": {"@nestjs/core": "10", "express": "4"},
                                    "scripts": {"start:api": "node dist/apps/api/main"}}),
        "apps/api/src/main.ts": "const app = await NestFactory.create(AppModule);\napp.connectMicroservice({});\n",
        "apps/billing/src/main.ts": "const app = await NestFactory.createMicroservice<MicroserviceOptions>(BillingModule, {});\n",
        "apps/billing/src/billing.processor.ts": "@Processor('billing')\nexport class BillingProcessor {}\n",
    })
    assert "express" not in res                                          # NestJS wins over its underlying express
    r = _roles(res["nestjs"])
    assert r["http:api"]["kind"] == "process" and r["http:api"]["code"] == ["apps/api"]
    assert r["microservice:billing"]["kind"] == "process"
    assert r["hybrid-microservice"]["kind"] == "switch"
    assert r["queue-processor"]["kind"] == "switch"


def test_express(tmp_path):
    r = _roles(_detect(tmp_path, {
        "package.json": json.dumps({"dependencies": {"express": "4", "bullmq": "5"},
                                    "scripts": {"start": "node src/server.js", "worker": "node src/worker.js"}}),
        "src/server.js": "const app = express();\napp.listen(3000);\n",
        "src/worker.js": "import { Worker } from 'bullmq';\nnew Worker('q', async () => {});\n",
    })["express"])
    assert r["web"]["deployed_alone"] is True
    assert r["worker"]["kind"] == "process" and r["worker"]["deployed_alone"] is True


def test_go_cmds(tmp_path):
    r = _roles(_detect(tmp_path, {
        "go.mod": "module github.com/acme/shop\n\ngo 1.22\n",
        "cmd/api/main.go": "package main\n\nfunc main() {}\n",
        "cmd/worker/main.go": "package main\n\nfunc main() {}\n",
        "internal/order/order.go": "package order\n",
        "Dockerfile": "RUN go build -o /bin/worker ./cmd/worker\nENTRYPOINT [\"/bin/worker\"]\n",
    })["go"])
    assert set(r) == {"api", "worker"}
    assert r["api"]["code"] == ["cmd/api"] and r["api"]["deployed_alone"] is None
    assert r["worker"]["deployed_alone"] is True


def test_dotnet_worker(tmp_path):
    r = _roles(_detect(tmp_path, {
        "src/Shop.Api/Shop.Api.csproj": '<Project Sdk="Microsoft.NET.Sdk.Web"></Project>\n',
        "src/Shop.Api/Program.cs": "builder.Services.AddHostedService<CacheWarmer>();\n",
        "src/Shop.Worker/Shop.Worker.csproj": '<Project Sdk="Microsoft.NET.Sdk.Worker"></Project>\n',
        "src/Shop.Worker/Program.cs": "Host.CreateDefaultBuilder(args).Build().Run();\n",
        "src/Shop.Core/Shop.Core.csproj": '<Project Sdk="Microsoft.NET.Sdk"></Project>\n',
    })["dotnet"])
    assert set(r) == {"Shop.Api", "Shop.Worker", "hosted:CacheWarmer"}  # class library has no process
    assert r["Shop.Worker"]["kind"] == "process" and r["Shop.Worker"]["code"] == ["src/Shop.Worker"]
    assert r["hosted:CacheWarmer"]["kind"] == "switch"


def test_jvm_mains(tmp_path):
    res = _detect(tmp_path, {
        "api/build.gradle.kts": 'dependencies { implementation("io.ktor:ktor-server-core:2") }\n',
        "api/src/main/kotlin/Api.kt": "fun main() {\n  embeddedServer(Netty, 8080) {}.start()\n}\n",
        "api/src/main/resources/application.conf": "ktor { application { modules = [ com.acme.ApplicationKt.module ] } }\n",
        "gw/pom.xml": "<dependency><groupId>io.micronaut</groupId></dependency>\n",
        "gw/src/main/java/Gw.java": "public class Gw { public static void main(String[] a) { Micronaut.run(Gw.class, a); } }\n",
        "q/pom.xml": "<dependency><groupId>io.quarkus</groupId></dependency>\n",
        "q/src/main/java/Cli.java": '@QuarkusMain(name = "importer")\npublic class Cli {}\n',
    })
    assert _roles(res["ktor"])["Api"]["kind"] == "process"
    assert _roles(res["ktor"])["module:module"]["kind"] == "switch"
    assert _roles(res["micronaut"])["Gw"]["code"] == ["gw"]
    assert _roles(res["quarkus"])["importer"]["kind"] == "process"


def test_plain_library_detects_nothing(tmp_path):
    assert frameworks.detect(tmp_path, _repo(tmp_path, {
        "package.json": json.dumps({"name": "left-pad", "main": "index.js"}),
        "index.js": "module.exports = (s) => s;\n",
        "pyproject.toml": "[project]\nname = 'mathlib'\n",
        "mathlib/transform.py": "def rotate(v): return v\n",
    })) == []


def test_deterministic(tmp_path):
    files = _repo(tmp_path, {"go.mod": "module x\n", "b/main.go": "package main\nfunc main() {}\n",
                             "a/main.go": "package main\nfunc main() {}\n"})
    assert frameworks.detect(tmp_path, files) == frameworks.detect(tmp_path, list(reversed(files)))
    assert json.dumps(frameworks.detect(tmp_path, files))


@pytest.mark.skipif(not ARTEMIS.exists(), reason="Artemis tree not fetched")
def test_artemis_smoke():
    from faultline import deploy, repos

    cfg = repos.load_config("artemis")
    files = sorted(subprocess.run(["git", "-C", str(ARTEMIS), "ls-files"], capture_output=True, text=True,
                                  check=True).stdout.splitlines())
    prod = [f for f in files if not deploy.non_product(f, cfg.get("non_product", []))]
    res = {d["framework"]: d for d in frameworks.detect(ARTEMIS, prod)}
    assert "spring" in res
    roles = _roles(res["spring"])
    for name, r in roles.items():
        print(f"artemis role {name:12s} kind={r['kind']:8s} deployed_alone={r['deployed_alone']}")
    assert roles["buildagent"]["kind"] == "process" and roles["buildagent"]["deployed_alone"] is True


def test_spring_reads_profiles_from_k8s_workloads(tmp_path):
    from faultline import frameworks
    files = {
        "build.gradle": 'plugins { id "org.springframework.boot" version "3" }\n',
        "src/main/java/shop/App.java": "@SpringBootApplication\nclass App { public static void main(String[] a) {} }\n",
        "src/main/java/shop/Constants.java": 'class Constants {\n static final String PROFILE_CORE = "core";\n'
                                             ' static final String PROFILE_WORKER = "worker";\n}\n',
        "src/main/java/shop/core/A.java": "@Profile(PROFILE_CORE)\nclass A {}\n",
        "src/main/java/shop/core/B.java": "@Profile(PROFILE_CORE)\nclass B {}\n",
        "src/main/java/shop/worker/W.java": "@Profile(PROFILE_WORKER)\nclass W {}\n",
        "helm/app/Chart.yaml": "name: app\n",
        "helm/app/templates/core.yaml": "kind: StatefulSet\nspec:\n  template:\n    spec:\n      containers:\n"
                                        "        - name: c\n          env:\n            - name: SPRING_PROFILES_ACTIVE\n"
                                        "              value: \"prod,core\"\n",
        "helm/app/templates/worker.yaml": "kind: StatefulSet\nspec:\n  template:\n    spec:\n      containers:\n"
                                          "        - name: w\n          env:\n            - name: SPRING_PROFILES_ACTIVE\n"
                                          "              value: \"prod,worker\"\n",
    }
    for rel, text in files.items():
        p = tmp_path / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text)
    spring = next(f for f in frameworks.detect(tmp_path, sorted(files)) if f["framework"] == "spring")
    worker = next(r for r in spring["roles"] if r["name"] == "worker")
    assert worker["kind"] == "process" and worker["deployed_alone"] is True
