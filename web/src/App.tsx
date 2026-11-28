import { useEffect, useState } from "react"
import { motion } from "motion/react"
import { BarChart3, Boxes, Network, SlidersHorizontal } from "lucide-react"

import { Receipt } from "@/components/Receipt"
import { AnimatedShinyText } from "@/components/ui/animated-shiny-text"
import { DEFAULT_CONFIG, isConfigModified } from "@/lib/config"
import { cn } from "@/lib/utils"
import type { Report, UiConfig } from "@/types"
import { ConfigView } from "@/views/ConfigView"
import { GlobalKpis } from "@/views/GlobalKpis"
import { GraphView } from "@/views/GraphView"
import { ModuleDetail } from "@/views/ModuleDetail"
import { SystemModules } from "@/views/SystemModules"

const VIEWS = [
  { id: "graph", label: "Graph", icon: Network },
  { id: "sm", label: "SM", title: "System Modules", icon: Boxes },
  { id: "kpis", label: "Global KPIs", icon: BarChart3 },
  { id: "config", label: "Config", icon: SlidersHorizontal },
] as const
export type View = (typeof VIEWS)[number]["id"]

const VIEW_LABELS: Record<View, string> = {
  graph: "Graph",
  sm: "System Modules",
  kpis: "Global KPIs",
  config: "Config",
}

export default function App() {
  const [report, setReport] = useState<Report | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [view, setView] = useState<View>("graph")
  const [selectedModule, setSelectedModule] = useState<string | null>(null)
  const [selectedFindingId, setSelectedFindingId] = useState<string | null>(null)
  const [config, setConfig] = useState<UiConfig>(DEFAULT_CONFIG)
  const [snapshotIndex, setSnapshotIndex] = useState(0)

  useEffect(() => {
    fetch("report.json")
      .then((r) => (r.ok ? r.json() : Promise.reject(new Error(`HTTP ${r.status}`))))
      .then((r: Report) => {
        setReport(r)
        if (r.snapshots && r.snapshots.length > 0) {
          setSnapshotIndex(r.snapshots.length - 1)
        }
        const fromHash = location.hash.slice(1)
        if (fromHash) {
          const byMod = r.modules.find((m) => m.name === fromHash)
          if (byMod) {
            setSelectedModule(byMod.name)
            return
          }
          const byFinding = r.findings.find((f) => f.id === fromHash)
          if (byFinding) {
            setSelectedModule(byFinding.entity.module)
            setSelectedFindingId(byFinding.id)
          }
        }
      })
      .catch((e) => setError(String(e)))
  }, [])

  const openModule = (name: string, findingId?: string) => {
    setSelectedModule(name)
    setSelectedFindingId(findingId ?? null)
    history.replaceState(null, "", `#${findingId ?? name}`)
  }

  const switchView = (next: View) => {
    setView(next)
    setSelectedModule(null)
    setSelectedFindingId(null)
    history.replaceState(null, "", " ")
  }

  const updateConfig = (patch: Partial<UiConfig>) => setConfig((prev) => ({ ...prev, ...patch }))
  const configModified = isConfigModified(config)

  if (error)
    return (
      <div className="grid min-h-screen place-items-center p-8 text-center text-zinc-300">
        <div>
          <p className="text-lg">Could not load report.json ({error}).</p>
          <p className="mt-2 text-zinc-500">
            Serve this folder over HTTP: <code className="text-zinc-300">faultline web artemis --serve</code>
          </p>
        </div>
      </div>
    )
  if (!report) return <div className="grid min-h-screen place-items-center text-zinc-500">Loading report…</div>

  return (
    <div className="min-h-screen bg-zinc-950 text-zinc-100">
      <header className="sticky top-0 z-40 border-b border-white/10 bg-zinc-950/85 backdrop-blur-xl">
        <div className="mx-auto flex max-w-[1500px] flex-wrap items-center gap-x-6 gap-y-3 px-6 py-3">
          <button onClick={() => switchView("graph")} className="flex items-baseline gap-3 text-left">
            <span className="text-xl font-semibold tracking-tight">Faultline</span>
            <span className="font-mono text-sm text-zinc-400">
              {report.repo.name} @ {report.repo.sha.slice(0, 10)}
            </span>
          </button>

          <nav className="flex gap-1 rounded-full border border-white/10 bg-white/[0.03] p-1" aria-label="Primary navigation">
            {VIEWS.map((v) => {
              const Icon = v.icon
              const active = view === v.id && !selectedModule
              return (
                <button
                  key={v.id}
                  title={"title" in v ? v.title : v.label}
                  onClick={() => switchView(v.id)}
                  className={cn(
                    "relative inline-flex items-center gap-1.5 rounded-full px-4 py-1.5 text-sm font-medium transition-colors",
                    active ? "text-zinc-950" : "text-zinc-400 hover:text-zinc-100",
                  )}
                >
                  {active && (
                    <motion.span
                      layoutId="nav-pill"
                      className="absolute inset-0 rounded-full bg-zinc-100"
                      transition={{ type: "spring", bounce: 0.15, duration: 0.45 }}
                    />
                  )}
                  <Icon className="relative size-3.5" />
                  <span className="relative">{v.label}</span>
                  {v.id === "config" && configModified && (
                    <span className="relative size-1.5 rounded-full bg-indigo-400" aria-label="Modified config" />
                  )}
                </button>
              )
            })}
          </nav>

          <div className="ml-auto hidden xl:block">
            <AnimatedShinyText className="text-xs">facts are deterministic · the LLM only explains</AnimatedShinyText>
          </div>
        </div>
        <Receipt report={report} />
      </header>

      <main className="mx-auto max-w-[1500px] px-6 py-7">
        {selectedModule ? (
          <ModuleDetail
            key={`${selectedModule}:${selectedFindingId ?? ""}`}
            report={report}
            moduleName={selectedModule}
            initialFindingId={selectedFindingId}
            config={config}
            backLabel={VIEW_LABELS[view]}
            onBack={() => {
              setSelectedModule(null)
              setSelectedFindingId(null)
            }}
            onSelectModule={(name) => openModule(name)}
          />
        ) : (
          <>
            {view === "graph" && (
              <GraphView
                report={report}
                config={config}
                onConfigChange={updateConfig}
                onSelectModule={(name) => openModule(name)}
                onOpenConfig={() => switchView("config")}
                snapshotIndex={snapshotIndex}
                onSnapshotChange={setSnapshotIndex}
              />
            )}
            {view === "sm" && <SystemModules report={report} config={config} onSelectModule={(name) => openModule(name)} />}
            {view === "kpis" && (
              <GlobalKpis
                report={report}
                config={config}
                onSelectModule={openModule}
                onOpenGraph={() => switchView("graph")}
              />
            )}
            {view === "config" && (
              <ConfigView
                report={report}
                config={config}
                onChange={updateConfig}
                onReset={() => setConfig(DEFAULT_CONFIG)}
              />
            )}
          </>
        )}
      </main>
    </div>
  )
}
