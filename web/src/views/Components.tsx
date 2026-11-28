import { useMemo, useState } from "react"
import { ChevronDown, ChevronRight } from "lucide-react"

import { StatStrip } from "@/components/StatStrip"
import { PageHeader, SubHeading } from "@/components/layout"
import { Badge } from "@/components/ui/badge"
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table"
import { fmt } from "@/lib/format"
import { cn } from "@/lib/utils"
import type { ArtifactComponents, Artifact, DeploymentRole, ExternalService, Report, RoleCandidate, Variant } from "@/types"

/** Top-down view (ADR 0010/0011/0013): artifacts → runtime roles → system components → cross-artifact links. */
export function ComponentsView({ report }: { report: Report }) {
  const units = report.units
  const comps = report.components
  const [selected, setSelected] = useState<string | null>(null)

  if (!units && !comps) {
    return (
      <div className="flex flex-col gap-4">
        <PageHeader title="System components" />
        <p className="text-sm text-muted-foreground">
          This report has no component data. Re-run <code className="font-mono">faultline analyze</code> and{" "}
          <code className="font-mono">faultline report</code> to include artifacts, runtime roles and components.
        </p>
      </div>
    )
  }

  const arts = units?.artifacts ?? []
  const nComps = (comps?.per_artifact ?? []).reduce((n, a) => n + a.components.length, 0)
  const workloads = (units?.deployment_roles ?? []).reduce((n, r) => n + r.workloads.length, 0)
  const stats = [
    { label: "Artifacts", value: fmt(arts.length), sub: arts.map((a) => a.runtime).join(" · ") },
    { label: "Production workloads", value: fmt(workloads), sub: "running in-repo artifacts" },
    { label: "System components", value: fmt(nComps), sub: `in ${comps?.per_artifact.length ?? 0} executable artifacts` },
    { label: "Client → server links", value: fmt(comps?.client_server_pairs.length ?? 0), sub: "component pairs via REST" },
  ]

  return (
    <div className="flex flex-col gap-10">
      <div className="flex flex-col gap-6">
        <PageHeader title="System components" />
        <StatStrip stats={stats} />
      </div>

      <Section title="Artifacts" count={arts.length} note="What the build produces (ADR 0011).">
        <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-3">
          {arts.map((a) => (
            <ArtifactCard key={a.id} a={a} role={units?.deployment_roles?.find((r) => r.artifact === a.id)} />
          ))}
        </div>
      </Section>

      {(comps?.per_artifact ?? []).map((pa) => (
        <ArtifactComponentsSection
          key={pa.artifact}
          pa={pa}
          artifact={arts.find((a) => a.id === pa.artifact)}
          selected={selected}
          onSelect={setSelected}
        />
      ))}

      {comps && comps.client_server_pairs.length > 0 && (
        <Section
          title="Client → server"
          count={comps.client_server_pairs.length}
          note="Client components calling server components over HTTP (REST calls matched to Spring endpoints)."
        >
          <PairList pairs={comps.client_server_pairs} selected={selected} onSelect={setSelected} />
        </Section>
      )}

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

function ArtifactComponentsSection({
  pa,
  artifact,
  selected,
  onSelect,
}: {
  pa: ArtifactComponents
  artifact?: Artifact
  selected: string | null
  onSelect: (id: string | null) => void
}) {
  const comps = useMemo(() => [...pa.components].sort((a, b) => b.loc - a.loc || a.id.localeCompare(b.id)), [pa.components])
  const maxLoc = comps[0]?.loc ?? 1
  const ag = pa.agreement
  const byKind = (k: string) => pa.disagreements.filter((d) => d.kind === k)
  return (
    <Section
      title={`Components · ${artifact?.name ?? shortId(pa.artifact)} (${artifact?.runtime ?? ""})`}
      count={comps.length}
      note={`${fmt(pa.entities)} entities clustered by dependencies, seeded with ${ag.folders} folders. Agreement with folders: ${Math.round(
        ag.share_in_folder_home_component * 100,
      )}% of entities in their folder's component, adjusted Rand index ${ag.adjusted_rand_index.toFixed(2)}.`}
    >
      <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-4">
        {comps.map((c) => {
          const active = selected === c.id
          return (
            <button
              key={c.id}
              type="button"
              onClick={() => onSelect(active ? null : c.id)}
              className={cn(
                "flex flex-col gap-2 rounded-xl border bg-card p-3 text-left transition-colors",
                active ? "border-primary ring-2 ring-primary/30" : "border-border hover:border-primary/50",
              )}
            >
              <span className="flex items-baseline justify-between gap-2">
                <span className="truncate font-semibold text-heading">{c.name}</span>
                <span className="font-mono text-xs tabular-nums text-muted-foreground">{fmt(c.loc)} LOC</span>
              </span>
              <span className="h-1 w-full rounded-full bg-muted">
                <span className="block h-1 rounded-full bg-primary" style={{ width: `${Math.max(2, (c.loc / maxLoc) * 100)}%` }} />
              </span>
              <span className="text-xs text-muted-foreground">
                {fmt(c.members.length)} entities · {c.folders.slice(0, 4).map(([f, n]) => `${f} ${n}`).join(", ")}
                {c.folders.length > 4 ? ` +${c.folders.length - 4}` : ""}
              </span>
            </button>
          )
        })}
      </div>
      <Collapsible label={`Differences to the folder structure: ${byKind("merge").length} merges · ${byKind("split").length} splits · ${pa.misplaced_total} misplaced`}>
        <ul className="flex flex-col divide-y divide-border border-t border-border text-xs">
          {byKind("merge").map((d) => (
            <li key={`m-${d.component}`} className="py-2">
              <Badge variant="secondary">merge</Badge> <span className="text-foreground">{(d.folders ?? []).join(" + ")}</span>
              <span className="text-muted-foreground"> → {shortId(d.component ?? "")}</span>
            </li>
          ))}
          {byKind("split").map((d) => (
            <li key={`s-${d.folder}`} className="py-2">
              <Badge variant="secondary">split</Badge> <span className="text-foreground">{d.folder}</span>
              <span className="text-muted-foreground"> → {(d.components ?? []).map(shortId).join(", ")}</span>
            </li>
          ))}
          {byKind("misplaced").slice(0, 15).map((d) => (
            <li key={`x-${d.entity}`} className="py-2">
              <Badge variant="outline">misplaced</Badge>{" "}
              <span className="font-mono text-foreground">{(d.entity ?? "").split(".").pop()}</span>
              <span className="text-muted-foreground">
                {" "}
                in {d.folder}, linked mostly to {shortId(d.component ?? "")}
              </span>
            </li>
          ))}
        </ul>
      </Collapsible>
    </Section>
  )
}

function PairList({ pairs, selected, onSelect }: { pairs: [string, string, number][]; selected: string | null; onSelect: (id: string | null) => void }) {
  const max = pairs[0]?.[2] ?? 1
  const shown = selected ? pairs.filter(([a, b]) => a === selected || b === selected) : pairs.slice(0, 20)
  return (
    <div className="flex flex-col gap-2">
      {selected && (
        <button type="button" onClick={() => onSelect(null)} className="w-fit text-xs text-link hover:underline">
          showing links of {shortId(selected)} · show all
        </button>
      )}
      <Table>
        <TableHeader>
          <TableRow className="text-xs hover:bg-transparent [&>th]:font-normal [&>th]:text-muted-foreground">
            <TableHead className="pl-0">Client component</TableHead>
            <TableHead>Server component</TableHead>
            <TableHead className="w-1/3 pr-0 text-right">Linked calls</TableHead>
          </TableRow>
        </TableHeader>
        <TableBody>
          {shown.map(([a, b, n]) => (
            <TableRow key={`${a}-${b}`}>
              <TableCell className="pl-0">
                <button type="button" className="hover:text-link" onClick={() => onSelect(a)}>
                  {shortId(a)}
                </button>
              </TableCell>
              <TableCell>
                <button type="button" className="hover:text-link" onClick={() => onSelect(b)}>
                  {shortId(b)}
                </button>
              </TableCell>
              <TableCell className="pr-0">
                <span className="flex items-center justify-end gap-2">
                  <span className="h-1 w-24 rounded-full bg-muted">
                    <span className="block h-1 rounded-full bg-primary" style={{ width: `${(n / max) * 100}%` }} />
                  </span>
                  <span className="w-8 text-right font-mono text-xs tabular-nums">{n}</span>
                </span>
              </TableCell>
            </TableRow>
          ))}
        </TableBody>
      </Table>
      {!selected && pairs.length > 20 && <p className="text-xs text-muted-foreground">Top 20 of {pairs.length}. Click a component to see all its links.</p>}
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
