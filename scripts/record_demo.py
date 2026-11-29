#!/usr/bin/env python3
"""Record a ~60-second 1080p demo video of Faultline on the Artemis repository.

Usage:
    .venv/bin/python scripts/record_demo.py [--url http://127.0.0.1:8724] [--out out/demo/artemis-demo.mp4]

Requires the local Faultline web server to be running (e.g. `.venv/bin/faultline web artemis --serve`).
"""

from __future__ import annotations

import argparse
import glob
import math
import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from playwright.sync_api import Locator, Page, sync_playwright

VIEWPORT = {"width": 1920, "height": 1080}

# Injected before page load: crisp SVG cursor + click ripple overlay + clean light-mode defaults.
CURSOR_INIT_JS = r"""
(() => {
  try {
    localStorage.setItem("faultline-theme", "light");
    localStorage.setItem("faultline.timeline.open", "0");
  } catch (_) {}

  const install = () => {
    if (document.getElementById("__demo_cursor_root")) return;
    const style = document.createElement("style");
    style.id = "__demo_cursor_style";
    style.textContent = `
      #__demo_cursor_root {
        position: fixed;
        inset: 0;
        pointer-events: none;
        z-index: 2147483647;
        overflow: hidden;
      }
      #__demo_cursor {
        position: fixed;
        top: 0;
        left: 0;
        width: 28px;
        height: 28px;
        transform: translate3d(-100px, -100px, 0);
        filter: drop-shadow(0 2px 4px rgba(0, 0, 0, 0.28));
        transition: transform 0.04s linear;
        will-change: transform;
      }
      .__demo_ripple {
        position: fixed;
        width: 36px;
        height: 36px;
        margin-left: -18px;
        margin-top: -18px;
        border-radius: 9999px;
        border: 2.5px solid rgba(37, 99, 235, 0.85);
        background: rgba(37, 99, 235, 0.16);
        pointer-events: none;
        animation: __demo_ripple_anim 0.55s cubic-bezier(0.16, 1, 0.3, 1) forwards;
      }
      @keyframes __demo_ripple_anim {
        0%   { transform: scale(0.35); opacity: 0.95; }
        100% { transform: scale(1.65); opacity: 0; }
      }
    `;
    (document.head || document.documentElement).appendChild(style);

    const root = document.createElement("div");
    root.id = "__demo_cursor_root";
    const cur = document.createElement("div");
    cur.id = "__demo_cursor";
    cur.innerHTML = `
      <svg viewBox="0 0 28 28" width="28" height="28" fill="none" xmlns="http://www.w3.org/2000/svg">
        <path d="M5.5 3.5L22.5 14.2L14.4 15.8L10.6 23.2L5.5 3.5Z"
              fill="#0f172a" stroke="#ffffff" stroke-width="2" stroke-linejoin="round"/>
      </svg>
    `;
    root.appendChild(cur);
    document.documentElement.appendChild(root);

    window.__demoMoveCursor = (x, y) => {
      cur.style.transform = `translate3d(${x - 4}px, ${y - 3}px, 0)`;
    };
    window.__demoClickRipple = (x, y) => {
      const r = document.createElement("div");
      r.className = "__demo_ripple";
      r.style.left = `${x}px`;
      r.style.top = `${y}px`;
      root.appendChild(r);
      setTimeout(() => r.remove(), 600);
    };
  };

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", install, { once: true });
  } else {
    install();
  }
})();
"""


def find_chromium_executable() -> str | None:
    """Return an installed ms-playwright chromium binary if the default one is missing."""
    cache = Path.home() / ".cache" / "ms-playwright"
    candidates = sorted(
        glob.glob(str(cache / "chromium-*" / "chrome-linux*" / "chrome")),
        reverse=True,
    )
    return candidates[0] if candidates else None


class DemoDirector:
    """Smooth cursor movement, click ripples, smooth scrolling, and scene timing."""

    def __init__(self, page: Page) -> None:
        self.page = page
        self.cx = 960.0
        self.cy = 540.0
        self.t0 = time.monotonic()
        self.cues: list[tuple[float, str]] = []

    def mark(self, label: str) -> None:
        elapsed = time.monotonic() - self.t0
        self.cues.append((elapsed, label))
        print(f"[{elapsed:5.1f}s] {label}", flush=True)

    def pause(self, seconds: float) -> None:
        self.page.wait_for_timeout(int(seconds * 1000))

    def move_to(self, x: float, y: float, duration: float = 0.65) -> None:
        steps = max(12, int(duration * 60))
        x0, y0 = self.cx, self.cy
        dt_ms = (duration * 1000.0) / steps
        for i in range(1, steps + 1):
            t = i / steps
            # Smooth cubic ease-in-out
            e = 4 * t * t * t if t < 0.5 else 1 - math.pow(-2 * t + 2, 3) / 2
            nx = x0 + (x - x0) * e
            ny = y0 + (y - y0) * e
            self.page.mouse.move(nx, ny)
            self.page.evaluate("([x, y]) => window.__demoMoveCursor?.(x, y)", [nx, ny])
            self.page.wait_for_timeout(dt_ms)
        self.cx, self.cy = x, y

    def click_at(self, x: float, y: float, move_s: float = 0.65, settle_s: float = 0.2) -> None:
        self.move_to(x, y, duration=move_s)
        self.page.wait_for_timeout(80)
        self.page.evaluate("([x, y]) => window.__demoClickRipple?.(x, y)", [x, y])
        self.page.mouse.click(x, y)
        if settle_s > 0:
            self.pause(settle_s)

    def click_locator(self, loc: Locator, move_s: float = 0.65, settle_s: float = 0.25) -> None:
        loc.scroll_into_view_if_needed()
        self.page.wait_for_timeout(120)
        box = loc.bounding_box()
        if not box:
            raise RuntimeError(f"Element has no bounding box: {loc}")
        x = box["x"] + box["width"] / 2
        y = box["y"] + box["height"] / 2
        self.click_at(x, y, move_s=move_s, settle_s=settle_s)

    def hover_locator(self, loc: Locator, move_s: float = 0.55) -> None:
        loc.scroll_into_view_if_needed()
        self.page.wait_for_timeout(80)
        box = loc.bounding_box()
        if not box:
            return
        x = box["x"] + box["width"] / 2
        y = box["y"] + box["height"] / 2
        self.move_to(x, y, duration=move_s)

    def smooth_scroll_to(self, target_y: float, duration: float = 1.6) -> None:
        start_y = float(self.page.evaluate("window.scrollY"))
        max_y = float(self.page.evaluate("Math.max(0, document.documentElement.scrollHeight - window.innerHeight)"))
        end_y = max(0.0, min(target_y, max_y))
        steps = max(20, int(duration * 60))
        dt_ms = (duration * 1000.0) / steps
        for i in range(1, steps + 1):
            t = i / steps
            e = 4 * t * t * t if t < 0.5 else 1 - math.pow(-2 * t + 2, 3) / 2
            y = start_y + (end_y - start_y) * e
            self.page.evaluate("(y) => window.scrollTo(0, y)", y)
            self.page.wait_for_timeout(dt_ms)


def record_demo(url: str, out_mp4: Path, keep_webm: bool = False) -> None:
    # Chromium fails on Linux if TMPDIR is very long (Unix socket path limit).
    os.environ["TMPDIR"] = "/tmp"
    out_mp4.parent.mkdir(parents=True, exist_ok=True)
    raw_dir = Path(tempfile.mkdtemp(prefix="faultline_demo_", dir="/tmp"))

    chrome_exe = find_chromium_executable()
    launch_kwargs: dict = {"headless": True}
    if chrome_exe:
        launch_kwargs["executable_path"] = chrome_exe

    video_path: Path | None = None
    with sync_playwright() as p:
        browser = p.chromium.launch(**launch_kwargs)
        context = browser.new_context(
            viewport=VIEWPORT,
            record_video_dir=str(raw_dir),
            record_video_size=VIEWPORT,
            color_scheme="light",
            device_scale_factor=1,
        )
        context.add_init_script(CURSOR_INIT_JS)
        page = context.new_page()

        # Navigate before starting the timer so the video opens cleanly on the rendered Start page.
        page.goto(url, wait_until="networkidle")
        page.locator("li button", has_text="artemis").first.wait_for(state="visible", timeout=15000)

        d = DemoDirector(page)
        page.evaluate("([x, y]) => window.__demoMoveCursor?.(x, y)", [d.cx, d.cy])

        # --- SCENE 1: Start page -> Open Artemis (~3.5s) ---
        d.mark("Scene 1: Start page — Repositories list")
        d.pause(1.3)
        artemis_btn = page.locator("li button", has_text="artemis").first
        d.mark("Open Artemis repository")
        d.click_locator(artemis_btn, move_s=0.65, settle_s=0.3)
        page.locator("h1", has_text="artemis").wait_for(state="visible", timeout=15000)
        page.locator("section[aria-label*='timeline']").wait_for(state="visible", timeout=15000)
        d.pause(0.6)

        # --- SCENE 2: Report view — Verdict, Check First, Drift since March 2025 (~8s) ---
        d.mark("Scene 2: Report view — Verdict & Check First")
        details_btn = page.locator("header button", has_text="Details").first
        if details_btn.is_visible():
            d.click_locator(details_btn, move_s=0.5, settle_s=0.9)
        else:
            d.pause(1.0)

        d.pause(0.9)
        d.mark("Scroll to Drift section (Better or worse after AI?)")
        scroll_h = float(page.evaluate("document.documentElement.scrollHeight"))
        d.smooth_scroll_to(scroll_h, duration=1.4)
        d.pause(1.6)
        d.smooth_scroll_to(0, duration=0.9)
        d.pause(0.3)

        # --- SCENE 3: Module Detail — Drill into ExerciseService & click "Evaluate with LLM" (~11s) ---
        d.mark("Scene 3: Module Detail — Drill into ExerciseService")
        # Pick the first unjudged finding in Check first (ExerciseService) so "Evaluate with LLM" is shown
        target_finding = page.locator("ol li h3 button", has_text="ExerciseService").first
        if not target_finding.is_visible():
            target_finding = page.locator("ol li h3 button").nth(1)
        d.click_locator(target_finding, move_s=0.6, settle_s=0.5)
        page.locator("h1").first.wait_for(state="visible", timeout=10000)
        d.pause(1.2)

        eval_btn = page.locator("main button", has_text="Evaluate with LLM").first
        eval_btn.wait_for(state="visible", timeout=10000)
        d.mark("Click 'Evaluate with LLM' and wait for live verdict")
        with page.expect_response(
            lambda r: "/api/judge" in r.url and r.request.method == "POST",
            timeout=45000,
        ):
            d.click_locator(eval_btn, move_s=0.65, settle_s=0.0)
        # Let the rendered LLM verdict, fix recommendation, and citations breathe
        d.pause(3.8)

        # --- SCENE 4: Graph view — Interactive coupling graph & Cycle ring (~11.5s) ---
        d.mark("Scene 4: Graph view — Show exercise in coupling graph")
        show_in_graph_btn = page.locator("main button", has_text="Show in graph").first
        if show_in_graph_btn.is_visible():
            d.click_locator(show_in_graph_btn, move_s=0.55, settle_s=0.8)
        else:
            d.click_locator(page.locator("nav button", has_text="Graph").first, move_s=0.55, settle_s=0.8)
        d.pause(1.4)

        # Switch to Cycle ring layout so the full dependency cycle is framed clearly
        cycle_ring_btn = page.locator("main button", has_text="Cycle ring").first
        if cycle_ring_btn.is_visible():
            d.mark("Switch graph to Cycle ring layout")
            d.click_locator(cycle_ring_btn, move_s=0.55, settle_s=2.0)
        else:
            d.pause(1.6)

        # Hover a ranked finding in the sidebar and pan cursor over the graph
        sidebar_item = page.locator("main button", has_text="ExerciseService").first
        if sidebar_item.is_visible():
            d.hover_locator(sidebar_item, move_s=0.5)
            d.pause(1.0)
        d.move_to(720, 520, duration=0.7)
        d.pause(1.0)

        # --- SCENE 5: Timeline scrubber — Historical snapshots (~13s) ---
        d.mark("Scene 5: Timeline scrubber — Expand & scrub snapshots")
        # Return to Report so the expanded sparkline + report header fill the frame cleanly
        report_nav = page.locator("nav button", has_text="Report").first
        d.click_locator(report_nav, move_s=0.5, settle_s=0.35)
        expand_btn = page.locator("button[aria-label='Show timeline details']").first
        d.click_locator(expand_btn, move_s=0.55, settle_s=0.9)

        timeline_sec = page.locator("section[aria-label*='timeline']").first
        chart_dots = timeline_sec.locator("svg g.cursor-pointer")
        dot_count = chart_dots.count()
        d.mark(f"Timeline scrub across {dot_count} historical snapshots")
        if dot_count >= 10:
            d.click_locator(chart_dots.nth(2), move_s=0.55, settle_s=1.0)
            d.click_locator(chart_dots.nth(7), move_s=0.55, settle_s=1.0)
            play_btn = timeline_sec.locator("button[aria-label*='timeline']").first
            d.click_locator(play_btn, move_s=0.5, settle_s=0.1)
            d.pause(2.7)
            d.click_locator(play_btn, move_s=0.4, settle_s=0.25)
        else:
            d.pause(4.5)

        collapse_btn = page.locator("button[aria-label='Hide timeline details']").first
        if collapse_btn.is_visible():
            d.click_locator(collapse_btn, move_s=0.45, settle_s=0.25)

        # --- SCENE 6: Runs view — Repo-scoped runs, metrics & verification receipt (~6s) ---
        d.mark("Scene 6: Runs view — Repo-scoped runs & timeline bar")
        runs_nav = page.locator("nav button", has_text="Runs").first
        d.click_locator(runs_nav, move_s=0.55, settle_s=0.6)
        d.pause(1.8)
        d.move_to(960, 480, duration=0.6)
        d.pause(1.7)

        d.mark("Recording complete")
        video = page.video
        context.close()
        browser.close()
        if video:
            video_path = Path(video.path())

    if not video_path or not video_path.exists():
        raise RuntimeError("Playwright did not produce a video file.")

    # Transcode to H.264 MP4 using imageio-ffmpeg
    import imageio_ffmpeg

    ffmpeg = imageio_ffmpeg.get_ffmpeg_exe()
    cmd = [
        ffmpeg,
        "-y",
        "-i",
        str(video_path),
        "-c:v",
        "libx264",
        "-preset",
        "medium",
        "-crf",
        "18",
        "-pix_fmt",
        "yuv420p",
        "-r",
        "30",
        "-movflags",
        "+faststart",
        str(out_mp4),
    ]
    print(f"Transcoding {video_path} -> {out_mp4} ...", flush=True)
    subprocess.run(cmd, check=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE)

    if keep_webm:
        shutil.copy2(video_path, out_mp4.with_suffix(".webm"))
    shutil.rmtree(raw_dir, ignore_errors=True)
    print(f"Saved: {out_mp4} ({out_mp4.stat().st_size / (1024 * 1024):.2f} MiB)", flush=True)


def main() -> int:
    parser = argparse.ArgumentParser(description="Record 1-minute Faultline demo video on Artemis.")
    parser.add_argument("--url", default="http://127.0.0.1:8724/", help="Base URL of local Faultline server")
    parser.add_argument("--out", default="out/demo/artemis-demo.mp4", help="Output MP4 path")
    parser.add_argument("--keep-webm", action="store_true", help="Also keep the raw .webm recording")
    args = parser.parse_args()
    record_demo(args.url, Path(args.out), keep_webm=args.keep_webm)
    return 0


if __name__ == "__main__":
    sys.exit(main())
