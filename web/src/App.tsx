import { useEffect, useState } from "react"
import { motion } from "motion/react"

import { AnimatedShinyText } from "@/components/ui/animated-shiny-text"
import { cn } from "@/lib/utils"
import type { Report } from "@/types"
import { Overview } from "@/views/Overview"
import { ModuleMap } from "@/views/ModuleMap"
import { Findings } from "@/views/Findings"
import { Campaigns } from "@/views/Campaigns"
import { Dsm } from "@/views/Dsm"
import { Receipt } from "@/components/Receipt"

const VIEWS = [
  { id: "overview", label: "Overview" },
  { id: "map", label: "Module map" },
  { id: "findings", label: "Findings" },
  { id: "campaigns", label: "Campaigns" },
  { id: "dsm", label: "DSM" },
] as const
export type View = (typeof VIEWS)[number]["id"]

export default function App() {
  const [report, setReport] = useState<Report | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [view, setView] = useState<View>("overview")
  const [findingId, setFindingId] = useState<string | null>(null)
  const [module, setModule] = useState<string | null>(null)

  useEffect(() => {
    fetch("report.json")
      .then((r) => (r.ok ? r.json() : Promise.reject(new Error(`HTTP ${r.status}`))))
      .then((r: Report) => {
        setReport(r)
        const fromHash = location.hash.slice(1)
        if (fromHash && r.findings.some((f) => f.id === fromHash)) {
          setFindingId(fromHash)
          setView("findings")
        } else setFindingId(r.findings[0]?.id ?? null)
      })
      .catch((e) => setError(String(e)))
  }, [])

  const openFinding = (id: string) => {
    setFindingId(id)
    setView("findings")
    history.replaceState(null, "", `#${id}`)
  }
  const openModule = (name: string | null) => {
    setModule(name)
    if (name) setView("map")
  }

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
      <header className="sticky top-0 z-40 border-b border-white/10 bg-zinc-950/80 backdrop-blur-xl">
        <div className="mx-auto flex max-w-[1500px] flex-wrap items-center gap-x-6 gap-y-3 px-6 py-3">
          <div className="flex items-baseline gap-3">
            <span className="text-xl font-semibold tracking-tight">Faultline</span>
            <span className="font-mono text-sm text-zinc-400">
              {report.repo.name} @ {report.repo.sha.slice(0, 10)}
            </span>
          </div>
          <nav className="flex gap-1 rounded-full border border-white/10 bg-white/[0.03] p-1">
            {VIEWS.map((v) => (
              <button
                key={v.id}
                onClick={() => setView(v.id)}
                className={cn(
                  "relative rounded-full px-4 py-1.5 text-sm font-medium transition-colors",
                  view === v.id ? "text-zinc-950" : "text-zinc-400 hover:text-zinc-100",
                )}
              >
                {view === v.id && (
                  <motion.span
                    layoutId="nav-pill"
                    className="absolute inset-0 rounded-full bg-zinc-100"
                    transition={{ type: "spring", bounce: 0.15, duration: 0.45 }}
                  />
                )}
                <span className="relative">{v.label}</span>
              </button>
            ))}
          </nav>
          <div className="ml-auto hidden xl:block">
            <AnimatedShinyText className="text-xs">facts are deterministic · the LLM only explains</AnimatedShinyText>
          </div>
        </div>
        <Receipt report={report} />
      </header>

      <main className="mx-auto max-w-[1500px] px-6 py-8">
        {view === "overview" && <Overview report={report} onFinding={openFinding} onModule={openModule} onView={setView} />}
        {view === "map" && (
          <ModuleMap report={report} module={module} onModule={setModule} findingId={findingId} onFinding={openFinding} />
        )}
        {view === "findings" && <Findings report={report} findingId={findingId} onFinding={openFinding} />}
        {view === "campaigns" && <Campaigns report={report} onModule={openModule} />}
        {view === "dsm" && <Dsm report={report} />}
      </main>
    </div>
  )
}
