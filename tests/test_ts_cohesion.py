"""Angular templates, TS member uses, LCOM4 for TS classes, multiple TS roots and in-repo package resolution."""

import json
from pathlib import Path

from faultline import model, parse_html, parse_ts, ts_cohesion

COMPONENT = b"""import { Component, inject } from '@angular/core';
import { ButtonDirective } from '@acme/ui/button';
import { helper } from 'app/shared/helper';

@Component({ selector: 'x-a', templateUrl: './a.component.html' })
export class AComponent {
  private courseService = inject(CourseService);
  private logger = inject(Logger);
  course?: Course;
  form = this.courseService.form();
  title = '';

  constructor(private http: HttpClient) {}

  ngOnInit() { this.load(); }
  load() { this.course = this.courseService.find(); }
  save() { this.courseService.save(this.form); }
  log(msg: string) { this.logger.info(msg); }
  isActive(id: number) { return id > 0; }
}
"""
TEMPLATE = """<h1>{{ course?.title | uppercase }}</h1>
<button (click)="save()" [disabled]="!form.valid">Save</button>
<span *ngIf="title as t; else empty">{{ t }}</span>
@for (c of courses; track c.id) { <li [class.on]="isActive(c.id)">{{ c.name }}</li> }
"""


def test_template_expressions():
    groups = parse_html.template_expressions(TEMPLATE)
    members = parse_html.template_members(TEMPLATE)
    assert members == ["course", "courses", "form", "isActive", "save", "title"]
    assert ["course"] in groups and ["form"] in groups and ["save"] in groups
    assert "t" not in members and "c" not in members and "empty" not in members and "uppercase" not in members


def test_ts_member_uses():
    t = parse_ts.parse(COMPONENT)["types"][0]
    assert {"courseService", "logger", "course", "form", "title", "http"} <= set(t["fields"])
    assert t["field_uses"] == {"form": ["courseService"]}
    uses = {m["name"]: m["uses"] for m in t["methods"]}
    assert uses["ngOnInit"] == ["load"] and uses["save"] == ["courseService", "form"]
    assert uses["isActive"] == []


def test_lcom4_component_and_service():
    t = parse_ts.parse(COMPONENT)["types"][0]
    groups = parse_html.template_expressions(TEMPLATE)
    r = ts_cohesion.lcom4(t, groups)
    # ngOnInit→load→course/courseService; save→courseService/form; log→logger is a separate group
    assert r["components"] == 2 and ["log"] in r["groups"]
    assert r["template_only"] == ["isActive"]                 # used from the template: not isolated, not excluded
    assert r["method_count"] == 5                             # constructor not counted
    no_tpl = ts_cohesion.lcom4(t, None)
    assert "isActive" in no_tpl["excluded_stateless"]          # pure helper without template use


def test_multiple_roots_and_package_exports(tmp_path, monkeypatch):
    files = {
        "web/app/course/a.component.ts": COMPONENT.decode(),
        "web/app/course/a.component.html": TEMPLATE,
        "web/app/shared/helper.ts": "export const helper = () => 1;\n",
        "web/app/course/a.component.spec.ts": "x",
        "web/app/course/a.fixtures.ts": "export const F = 1;\n",
        "libs/ui/package.json": json.dumps({"name": "@acme/ui", "exports": {".": "./src/public-api.ts",
                                                                             "./button": "./src/lib/button/index.ts"}}),
        "libs/ui/src/public-api.ts": "export * from './lib/button';\n",
        "libs/ui/src/lib/button/index.ts": "export * from './button.directive';\n",
        "libs/ui/src/lib/button/button.directive.ts": "export class ButtonDirective { click() { this.x(); } x() {} }\n",
        "tsconfig.json": json.dumps({"compilerOptions": {"paths": {"app/*": ["./web/app/*"],
                                                                   "@acme/ui/*": ["./libs/ui/dist/*"]}}}),
    }
    for rel, text in files.items():
        p = tmp_path / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text)
    monkeypatch.setattr(model, "list_files", lambda git_dir, sha: sorted(files))
    cfg = {"name": "t", "ts": {"root": "web/app", "tsconfig": "tsconfig.json",
                               "roots": [{"path": "libs/ui/src/lib", "prefix": "ui"}, {"path": "libs/ui/src", "prefix": "ui"}]}}
    m = model.build(cfg, tmp_path, Path("."), "sha")
    ts = m["ts_files"]
    assert "f:web/app/course/a.fixtures.ts" not in ts and "f:web/app/course/a.component.spec.ts" not in ts
    assert ts["f:web/app/course/a.component.ts"]["module"] == "course"            # main root: plain names
    assert ts["f:libs/ui/src/lib/button/button.directive.ts"]["module"] == "ui:button"
    assert ts["f:libs/ui/src/public-api.ts"]["module"] == "ui:(root)"
    comp = ts["f:web/app/course/a.component.ts"]
    assert comp["template"] == "web/app/course/a.component.html" and "save" in comp["template_members"]
    edges = set(m["ts_edges"])
    assert ("f:web/app/course/a.component.ts", "f:libs/ui/src/lib/button/index.ts") in edges   # via exports
    assert ("f:web/app/course/a.component.ts", "f:web/app/shared/helper.ts") in edges          # via alias
    assert m["ts_imports"]["internal"] == m["ts_imports"]["resolved"]
    coh = ts_cohesion.build(m)
    assert coh["f:web/app/course/a.component.ts"]["components"] == 2
    assert coh["f:libs/ui/src/lib/button/button.directive.ts"]["components"] == 1
    assert json.dumps(coh, sort_keys=True) == json.dumps(ts_cohesion.build(m), sort_keys=True)
