import { useMemo, useState } from "react"
import { ChevronDown, ChevronRight } from "lucide-react"

import { StatStrip } from "@/components/StatStrip"
import { PageHeader, SubHeading } from "@/components/layout"
import { Badge } from "@/components/ui/badge"
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table"
import { fmt } from "@/lib/format"
import { cn } from "@/lib/utils"
import type { Artifact, DeploymentRole, ExternalService, Feature, Features, LensFinding, Report, RoleCandidate, Variant } from "@/types"

/** Top-down view (ADR 0018): artifacts → runtime roles → features (server + web parts) → declared modules,
 * plus the clustering lens (declared modules that behave as one, with stability support and code lines). */
export function ComponentsView({ report, onSelectModule }: { report: Report; onSelectModule?: (name: string) => void }) {
  const units = report.units
  const feats = report.features
  const lens = report.lens_findings ?? []

  if (!units && !feats) {
    return (
      <div className="flex flex-col gap-4">
        <PageHeader title="System components" />
        <p className="text-sm text-muted-foreground">
          This report has no component data. Re-run <code className="font-mono">faultline analyze</code> and{" "}
          <code className="font-mono">faultline report</code>.
        </p>
      </div>
    )
  }

  const arts = units?.artifacts ?? []
  const fc = (feats?.counts ?? {}) as Record<string, number>
  const stats = [
    { label: "Artifacts", value: fmt(arts.length), sub: arts.map((a) => a.runtime).join(" · ") },
    { label: "Runtime roles", value: fmt(feats?.roles.length ?? 0), sub: "from deployment evidence" },
    { label: "Features", value: fmt(feats?.features.length ?? 0), sub: `${fmt(fc.cross_tier ?? 0)} span server + web` },
    { label: "Lens findings", value: fmt(lens.length), sub: "declared modules that behave as one" },
  ]

  return (
    <div className="flex flex-col gap-10">
      <div className="flex flex-col gap-6">
        <PageHeader title="System components" />
        <StatStrip stats={stats} />
      </div>

      <Section title="Artifacts" count={arts.length} note="What the build produces.">
        <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-3">
          {arts.map((a) => (
            <ArtifactCard key={a.id} a={a} role={units?.deployment_roles?.find((r) => r.artifact === a.id)} />
          ))}
        </div>
      </Section>

      {feats && <RolesSection feats={feats} onSelectModule={onSelectModule} />}
      {feats && <FeaturesSection feats={feats} onSelectModule={onSelectModule} />}
      {lens.length > 0 && <LensSection findings={lens} report={report} onSelectModule={onSelectModule} />}

      {units && (
        <Section
          title="Runtime-role candidates"
          note="Generic signals: A deployment descriptor builds/launches it · B entry point · C reached only via data-only types. Framework readers only verify."
        >
          <Variants variants={units.variants} />
          <CandidateTable candidates={units.candidates.filter((c) => c.passes > 0 || Object.keys(c.framework ?? {}).length > 0)} />
        </Section>
      )}

      {units && (
        <Section title="External services" count={units.external_services.length} note="Black boxes from production deployment files.">
          <Services services={units.external_services} />
        </Section>
      )}
    </div>
  )
}

function Section({ title, count, note, children }: { title: string; count?: number; note?: string; children: React.ReactNode }) {
  return (
    <section className="flex min-w-0 flex-col gap-3 border-t border-border pt-8">
      <div className="flex flex-col gap-1">
        <SubHeading count={count}>{title}</SubHeading>
        {note && <p className="text-xs text-muted-foreground">{note}</p>}
      </div>
      {children}
    </section>
  )
}

function shortId(id: string) {
  return id.replace(/^comp:[^:]+:/, "").replace(/^art:[^:]+:/, "")
}

function Collapsible({ label, children, defaultOpen = false }: { label: React.ReactNode; children: React.ReactNode; defaultOpen?: boolean }) {
  const [open, setOpen] = useState(defaultOpen)
  return (
    <div className="flex flex-col gap-2">
      <button
        type="button"
        onClick={() => setOpen((o) => !o)}
        className="inline-flex w-fit items-center gap-1 rounded-sm text-xs text-link hover:underline"
        aria-expanded={open}
      >
        {open ? <ChevronDown className="size-3.5" /> : <ChevronRight className="size-3.5" />}
        {label}
      </button>
      {open && children}
    </div>
  )
}

function ArtifactCard({ a, role }: { a: Artifact; role?: DeploymentRole }) {
  return (
    <div className="flex flex-col gap-3 rounded-xl border border-border bg-card p-4">
      <div className="flex items-baseline justify-between gap-2">
        <span className="font-semibold text-heading">{a.name}</span>
        <span className="flex gap-1">
          <Badge variant="secondary">{a.runtime}</Badge>
          <Badge variant="outline">{a.kind}</Badge>
        </span>
      </div>
      <dl className="grid grid-cols-3 gap-2 text-xs">
        <div>
          <dt className="text-muted-foreground">LOC</dt>
          <dd className="font-mono tabular-nums text-foreground">{fmt(a.loc)}</dd>
        </div>
        <div>
          <dt className="text-muted-foreground">Files</dt>
          <dd className="font-mono tabular-nums text-foreground">{fmt(a.files)}</dd>
        </div>
        <div>
          <dt className="text-muted-foreground">Ext. deps</dt>
          <dd className="font-mono tabular-nums text-foreground">{fmt(a.external_deps.length)}</dd>
        </div>
      </dl>
      <p className="text-xs text-muted-foreground">{a.languages.slice(0, 4).map(([l, n]) => `${l} ${fmt(n)}`).join(" · ")}</p>
      {(a.uses_in_repo.length > 0 || a.bundles.length > 0) && (
        <p className="text-xs text-foreground">
          {a.bundles.map((b) => `bundles ${shortId(b)}`).concat(a.uses_in_repo.map((u) => `uses ${shortId(u)}`)).join(" · ")}
        </p>
      )}
      {role && (
        <Collapsible label={`runs as ${role.workloads.length} production workloads`}>
          <ul className="flex flex-col gap-2 text-xs">
            {role.workloads.map((w) => (
              <li key={w.file} className="flex flex-col gap-0.5">
                <span className="font-medium text-foreground">{w.workload}</span>
                <span className="font-mono text-[11px] text-muted-foreground">{w.file}</span>
                {w.distinguishing_config.SPRING_PROFILES_ACTIVE && (
                  <span className="font-mono text-[11px] text-foreground">
                    profiles: {w.distinguishing_config.SPRING_PROFILES_ACTIVE.replace(/\{\{.*?\}\}/g, "")}
                  </span>
                )}
              </li>
            ))}
            <li className="text-muted-foreground">differs by: {role.distinguishing_keys.join(", ")}</li>
          </ul>
        </Collapsible>
      )}
    </div>
  )
}

const VARIANT_LABELS: Record<string, string> = { any_one: "Any one signal", two_of_three: "Two of three", all_three: "All three" }

function Variants({ variants }: { variants: Record<string, Variant> }) {
  return (
    <div className="grid gap-3 md:grid-cols-3">
      {(["any_one", "two_of_three", "all_three"] as const).map((k) => {
        const v = variants[k]
        if (!v) return null
        return (
          <div key={k} className="flex flex-col gap-2 rounded-xl border border-border bg-card p-3">
            <span className="flex items-baseline justify-between">
              <span className="text-sm font-semibold text-heading">{VARIANT_LABELS[k]}</span>
              <span className="font-mono text-xs text-muted-foreground">{v.count} selected</span>
            </span>
            <span className="flex flex-wrap gap-1">
              {v.components.map((c) => (
                <Badge key={c} variant="secondary" className="font-mono">
                  {c.replace(/^(art|mod):/, "")}
                </Badge>
              ))}
            </span>
            <span className="text-xs text-muted-foreground">
              {v.nested_pairs.length} nested · {v.files_counted_more_than_once} files counted twice
              {v.framework_check.process_not_selected.length > 0 &&
                ` · framework processes not selected: ${v.framework_check.process_not_selected.map((x) => x.replace(/^(art|mod):[^:]+:/, "")).join(", ")}`}
            </span>
          </div>
        )
      })}
    </div>
  )
}

function Chip({ on, label, title }: { on: boolean; label: string; title?: string }) {
  return (
    <span
      title={title}
      className={cn(
        "inline-flex size-5 items-center justify-center rounded-full font-mono text-[11px]",
        on ? "bg-primary text-primary-foreground" : "bg-muted text-muted-foreground",
      )}
    >
      {label}
    </span>
  )
}

function CandidateTable({ candidates }: { candidates: RoleCandidate[] }) {
  const rows = [...candidates].sort((a, b) => b.passes - a.passes || a.id.localeCompare(b.id))
  return (
    <Table>
      <TableHeader>
        <TableRow className="text-xs hover:bg-transparent [&>th]:font-normal [&>th]:text-muted-foreground">
          <TableHead className="pl-0">Candidate</TableHead>
          <TableHead>Level</TableHead>
          <TableHead className="text-right">LOC</TableHead>
          <TableHead>Signals</TableHead>
          <TableHead className="pr-0">Framework check (verification only)</TableHead>
        </TableRow>
      </TableHeader>
      <TableBody>
        {rows.map((c) => (
          <TableRow key={c.id}>
            <TableCell className="pl-0 font-mono text-xs text-foreground">{c.id.replace(/^(art|mod):/, "")}</TableCell>
            <TableCell className="text-xs text-muted-foreground">{c.level}</TableCell>
            <TableCell className="text-right font-mono text-xs tabular-nums">{fmt(c.size.loc)}</TableCell>
            <TableCell>
              <span className="flex gap-1">
                <Chip on={c.signals.A.pass} label="A" title={(c.signals.A.evidence ?? []).join("\n")} />
                <Chip on={c.signals.B.pass} label="B" title={(c.signals.B.evidence ?? []).join("\n")} />
                <Chip
                  on={c.signals.C.pass}
                  label="C"
                  title={
                    c.level === "module"
                      ? `inbound: ${c.signals.C.inbound_behaviour_edges ?? 0} behaviour / ${c.signals.C.inbound_data_only_edges ?? 0} data / ${c.signals.C.inbound_utility_edges ?? 0} utility`
                      : (c.signals.C.in_process_users ?? []).join("\n") || "not used in-process"
                  }
                />
              </span>
            </TableCell>
            <TableCell className="pr-0 text-xs text-muted-foreground">
              {Object.entries(c.framework ?? {})
                .map(([k, v]) => `${k.replace(/^[^:]+:/, "")}: ${v}`)
                .join(" · ") || "–"}
            </TableCell>
          </TableRow>
        ))}
      </TableBody>
    </Table>
  )
}

function Services({ services }: { services: ExternalService[] }) {
  const uniq = useMemo(() => {
    const m = new Map<string, ExternalService>()
    for (const s of services) {
      const cur = m.get(s.name)
      if (!cur || (!cur.image && s.image)) m.set(s.name, s)
    }
    return [...m.values()].sort((a, b) => a.name.localeCompare(b.name))
  }, [services])
  return (
    <ul className="flex flex-wrap gap-2">
      {uniq.map((s) => {
        const d = s.dev_tool
        const title = d
          ? `${d.tool} (${d.category})\n${d.kind === "prod_critical" ? "product depends on it: " + (d.depends_on_evidence ?? []).join("; ") : "nothing in the product depends on it"}${
              d.exposes_to?.length ? "\nproduct only exposes to it: " + d.exposes_to.join("; ") : ""
            }`
          : s.image || s.build
        return (
          <li key={s.name} title={title}>
            {d?.kind === "prod_critical" ? (
              <span className="inline-flex items-center gap-1.5 rounded-full border border-destructive/40 bg-destructive/10 px-2.5 py-1 text-xs font-medium text-destructive">
                {s.name} <span className="font-normal">· dev tool, prod-critical</span>
              </span>
            ) : d?.kind === "lingering" ? (
              <span className="inline-flex items-center gap-1.5 rounded-full border border-dashed border-border px-2.5 py-1 text-xs text-muted-foreground">
                {s.name} <span>· dev tool, lingering</span>
              </span>
            ) : (
              <span className="inline-flex items-center rounded-full border border-border bg-card px-2.5 py-1 text-xs text-foreground">{s.name}</span>
            )}
          </li>
        )
      })}
    </ul>
  )
}

const modName = (id: string) => id.replace(/^m:/, "")

function ModuleLink({ id, onSelectModule }: { id: string; onSelectModule?: (name: string) => void }) {
  return (
    <button
      type="button"
      onClick={() => onSelectModule?.(modName(id))}
      className="rounded-sm font-mono text-xs text-link hover:underline"
    >
      {modName(id)}
    </button>
  )
}

function RolesSection({ feats, onSelectModule }: { feats: Features; onSelectModule?: (name: string) => void }) {
  return (
    <Section
      title="Runtime roles"
      count={feats.roles.length}
      note="Processes the deployment runs separately, from generic signals only. Candidates without such evidence are listed with the reason."
    >
      <div className="flex flex-col gap-2">
        {feats.roles.map((r) => (
          <div key={r.id} className="flex flex-wrap items-baseline gap-2 text-sm">
            <Badge variant="secondary">{r.name}</Badge>
            <span className="text-xs text-muted-foreground">{shortId(r.artifact)} · selected by {r.selected_by.join(", ")} · modules</span>
            {r.modules.map((m) => (
              <ModuleLink key={m} id={m} onSelectModule={onSelectModule} />
            ))}
          </div>
        ))}
        {feats.not_selected_roles.length > 0 && (
          <Collapsible label={`${feats.not_selected_roles.length} candidates not selected`}>
            <ul className="flex flex-col gap-1 text-xs text-muted-foreground">
              {feats.not_selected_roles.map((n) => (
                <li key={n.candidate}>
                  <span className="font-mono">{modName(n.module)}</span>: {n.reason}
                </li>
              ))}
            </ul>
          </Collapsible>
        )}
      </div>
    </Section>
  )
}

function FeaturesSection({ feats, onSelectModule }: { feats: Features; onSelectModule?: (name: string) => void }) {
  const [open, setOpen] = useState<string | null>(null)
  const rows = useMemo(() => [...feats.features].sort((a, b) => b.size.loc - a.size.loc || a.id.localeCompare(b.id)), [feats])
  const edgesOf = (f: Feature) =>
    feats.feature_edges.filter((e) => e.kind === "imports" && (e.source === f.id || e.target === f.id)).sort((a, b) => b.weight - a.weight)
  return (
    <Section
      title="Features"
      count={rows.length}
      note="A feature is a declared module with its server part and web part, aligned by name or by most REST calls. All facts are measured on the declared modules; features only add them up."
    >
      <Table>
        <TableHeader>
          <TableRow>
            <TableHead>Feature</TableHead>
            <TableHead>Parts</TableHead>
            <TableHead className="text-right">LOC</TableHead>
            <TableHead>Aligned by</TableHead>
            <TableHead className="text-right">REST calls inside</TableHead>
          </TableRow>
        </TableHeader>
        <TableBody>
          {rows.map((f) => (
            <FeatureRow key={f.id} f={f} open={open === f.id} onToggle={() => setOpen(open === f.id ? null : f.id)} edges={open === f.id ? edgesOf(f) : []} onSelectModule={onSelectModule} />
          ))}
        </TableBody>
      </Table>
      {feats.ambiguous.length > 0 && (
        <p className="text-xs text-muted-foreground">
          Not aligned (no clear majority of REST calls): {feats.ambiguous.map((a) => modName(a.module)).join(", ")}
        </p>
      )}
    </Section>
  )
}

function FeatureRow({ f, open, onToggle, edges, onSelectModule }: { f: Feature; open: boolean; onToggle: () => void; edges: Features["feature_edges"]; onSelectModule?: (name: string) => void }) {
  const method = f.alignment.method === "cross_tier"
    ? ((f.alignment.web as { method: string }[] | undefined) ?? []).map((w) => w.method).join(", ") || "name"
    : f.alignment.method.replace("_", " ")
  return (
    <>
      <TableRow className="cursor-pointer" onClick={onToggle}>
        <TableCell className="font-medium">
          <span className="inline-flex items-center gap-1">
            {open ? <ChevronDown className="size-3.5" /> : <ChevronRight className="size-3.5" />}
            {f.name}
          </span>
        </TableCell>
        <TableCell className="text-xs text-muted-foreground">
          {f.tiers.join(" + ")} · {f.parts.length} module{f.parts.length === 1 ? "" : "s"}
        </TableCell>
        <TableCell className="text-right tabular-nums">{fmt(f.size.loc)}</TableCell>
        <TableCell className="text-xs">{method}</TableCell>
        <TableCell className="text-right tabular-nums">{fmt(f.internal.rest_calls)}</TableCell>
      </TableRow>
      {open && (
        <TableRow>
          <TableCell colSpan={5} className="bg-muted/30">
            <div className="flex flex-col gap-2 py-1">
              <div className="flex flex-wrap gap-x-3 gap-y-1">
                {f.parts.map((p) => (
                  <span key={p.module} className="inline-flex items-baseline gap-1">
                    <span className="text-[11px] text-muted-foreground">{p.tier}</span>
                    <ModuleLink id={p.module} onSelectModule={onSelectModule} />
                  </span>
                ))}
              </div>
              {edges.length > 0 && (
                <p className="text-xs text-muted-foreground">
                  Heaviest import links:{" "}
                  {edges.slice(0, 6).map((e) => `${(e.source === f.id ? "→ " + e.target : "← " + e.source).replace("feat:", "")} ${e.weight}${e.breaks ? ` (${e.breaks} breaks)` : ""}`).join(" · ")}
                </p>
              )}
            </div>
          </TableCell>
        </TableRow>
      )}
    </>
  )
}

function LensSection({ findings, report, onSelectModule }: { findings: LensFinding[]; report: Report; onSelectModule?: (name: string) => void }) {
  const [open, setOpen] = useState<string | null>(findings[0]?.id ?? null)
  const stab = report.lens?.stability ?? {}
  return (
    <Section
      title="Modules that behave as one"
      count={findings.length}
      note={"The clustering read against the declared modules. Support = share of 10 reordered clustering runs that find the same fact; low support means the fact depends on the run. Stability per artifact: " +
        Object.entries(stab).map(([a, v]) => `${shortId(a)} ${v.mean_pairwise_ari}`).join(" · ") + ". Order is a placeholder, not a ranking."}
    >
      <div className="flex flex-col gap-3">
        {findings.map((f) => (
          <div key={f.id} className="flex flex-col gap-2 rounded-xl border border-border bg-card p-4">
            <button type="button" className="flex flex-wrap items-baseline gap-2 text-left" onClick={() => setOpen(open === f.id ? null : f.id)}>
              <Badge variant={f.support >= 0.5 ? "secondary" : "outline"} className="tabular-nums">
                support {Math.round(f.support * 100)}%
              </Badge>
              <span className="text-sm font-medium">{f.kind === "fused" ? f.name : `${f.name} falls apart`}</span>
              <span className="text-xs text-muted-foreground">
                {shortId(f.artifact)}
                {f.facts.behaviour_edges_between !== undefined && ` · ${fmt(f.facts.behaviour_edges_between)} behaviour imports between them`}
                {f.facts.boundary_breaks_between ? ` · ${fmt(f.facts.boundary_breaks_between)} boundary breaks` : ""}
                {f.facts.same_scc ? " · all in one cycle" : ""}
              </span>
            </button>
            {open === f.id && (
              <div className="flex flex-col gap-2">
                <div className="flex flex-wrap gap-2">
                  {f.modules.map((m) => (
                    <ModuleLink key={m} id={m} onSelectModule={onSelectModule} />
                  ))}
                </div>
                {(f.snippets ?? []).map((sn) => (
                  <div key={sn.id} className="flex flex-col gap-1">
                    <div className="flex flex-wrap items-baseline gap-2 text-[11px] text-muted-foreground">
                      {sn.permalink ? (
                        <a href={sn.permalink} target="_blank" rel="noreferrer" className="font-mono text-link hover:underline">
                          {sn.file}:{sn.start}-{sn.end}
                        </a>
                      ) : (
                        <span className="font-mono">{sn.file}:{sn.start}-{sn.end}</span>
                      )}
                      <span>{sn.why}</span>
                    </div>
                    <pre className="overflow-x-auto rounded-md bg-muted/50 p-2 font-mono text-[11px] leading-relaxed">{sn.code}</pre>
                  </div>
                ))}
              </div>
            )}
          </div>
        ))}
      </div>
    </Section>
  )
}
