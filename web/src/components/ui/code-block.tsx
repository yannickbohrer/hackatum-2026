"use client";
import React from "react";
import { PrismLight as SyntaxHighlighter } from "react-syntax-highlighter";
import java from "react-syntax-highlighter/dist/esm/languages/prism/java";
import typescript from "react-syntax-highlighter/dist/esm/languages/prism/typescript";
import atomDark from "react-syntax-highlighter/dist/esm/styles/prism/atom-dark";

// Faultline only shows Java and TypeScript; register just those to keep the bundle small.
SyntaxHighlighter.registerLanguage("java", java);
SyntaxHighlighter.registerLanguage("typescript", typescript);
import { Check, Copy } from "lucide-react";

type CodeBlockProps = {
  language: string;
  filename: string;
  highlightLines?: number[];
  /** First line number shown; highlightLines are absolute line numbers (Faultline snippets start mid-file). */
  startingLineNumber?: number;
  /** Optional element rendered at the right of the header (e.g. a permalink). */
  headerRight?: React.ReactNode;
} & (
  | {
      code: string;
      tabs?: never;
    }
  | {
      code?: never;
      tabs: Array<{
        name: string;
        code: string;
        language?: string;
        highlightLines?: number[];
      }>;
    }
);

export const CodeBlock = ({
  language,
  filename,
  code,
  highlightLines = [],
  startingLineNumber = 1,
  headerRight,
  tabs = [],
}: CodeBlockProps) => {
  const [copied, setCopied] = React.useState(false);
  const [activeTab, setActiveTab] = React.useState(0);

  const tabsExist = tabs.length > 0;

  const copyToClipboard = async () => {
    const textToCopy = tabsExist ? tabs[activeTab].code : code;
    if (textToCopy) {
      await navigator.clipboard.writeText(textToCopy);
      setCopied(true);
      setTimeout(() => setCopied(false), 2000);
    }
  };

  const activeCode = tabsExist ? tabs[activeTab].code : code;
  const activeLanguage = tabsExist
    ? tabs[activeTab].language || language
    : language;
  const activeHighlightLines = tabsExist
    ? tabs[activeTab].highlightLines || []
    : highlightLines;

  return (
    <div className="relative w-full rounded-lg bg-[#0E1117] p-4 font-mono text-sm">
      <div className="flex flex-col gap-2">
        {tabsExist && (
          <div className="flex  overflow-x-auto">
            {tabs.map((tab, index) => (
              <button
                key={index}
                onClick={() => setActiveTab(index)}
                className={`px-3 !py-2 text-xs transition-colors font-sans ${
                  activeTab === index
                    ? "text-white"
                    : "text-zinc-400 hover:text-zinc-200"
                }`}
              >
                {tab.name}
              </button>
            ))}
          </div>
        )}
        {!tabsExist && filename && (
          <div className="flex items-center justify-between gap-4 py-2">
            <div className="min-w-0 text-xs text-zinc-400 break-all">{filename}</div>
            <div className="flex shrink-0 items-center gap-3">{headerRight}
            <button
              type="button"
              onClick={copyToClipboard}
              aria-label={copied ? "Copied" : "Copy code"}
              className="flex items-center gap-1 rounded-sm text-xs text-zinc-400 hover:text-zinc-200 transition-colors font-sans"
            >
              {copied ? <Check className="size-3.5" /> : <Copy className="size-3.5" />}
            </button></div>
          </div>
        )}
      </div>
      <SyntaxHighlighter
        language={activeLanguage}
        style={atomDark}
        customStyle={{
          margin: 0,
          padding: 0,
          background: "transparent",
          fontSize: "0.875rem", // text-sm equivalent
        }}
        wrapLines={true}
        showLineNumbers={true}
        startingLineNumber={startingLineNumber}
        lineProps={(lineNumber) => ({
          style: {
            backgroundColor: activeHighlightLines.includes(lineNumber)
              ? "rgba(59,130,246,0.22)"
              : "transparent",
            display: "block",
            boxShadow: activeHighlightLines.includes(lineNumber) ? "inset 3px 0 0 #60A5FA" : "none",
            width: "100%",
          },
        })}
        PreTag="div"
      >
        {String(activeCode)}
      </SyntaxHighlighter>
    </div>
  );
};
