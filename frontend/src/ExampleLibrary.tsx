import { useState } from "react"
import { num } from "./common"
import { examples, type Example } from "./examples"

type Select = (example: Example) => void

function maliciousLines(lines: string[]) {
  return lines
    .flatMap((line, i) => (JSON.parse(line).label === "malicious" ? [i + 1] : []))
    .join(", ")
}

function Scenario({ example, index, onLoad }: { example: Example; index: number; onLoad: Select }) {
  const [expanded, setExpanded] = useState(false)
  const training = example.training.trim().split("\n")
  const heldOut = example.held_out.trim().split("\n")
  const keyId = "answer-" + index
  return (
    <li className="scenario">
      <div className="case-intro">
        <div className="eyebrow">
          <span>[{num(index)}]</span> {example.platform}
        </div>
        <h2>{example.title}</h2>
        <p className="muted">{example.description}</p>
      </div>
      <span className="case-count">
        <span className="mobile-label">training </span>
        {training.length}
      </span>
      <span className="case-count">
        <span className="mobile-label">held-out </span>
        {heldOut.length}
      </span>
      <div className="case-actions">
        <button
          className="outline load-case"
          aria-label={"load " + example.title}
          onClick={() => onLoad(example)}
        >
          load <span aria-hidden="true">-&gt;</span>
        </button>
        <button
          className="answer-toggle"
          aria-label={"answer key for " + example.title}
          aria-expanded={expanded}
          aria-controls={keyId}
          onClick={() => setExpanded(!expanded)}
        >
          [{expanded ? "-" : "+"}] answer key
        </button>
      </div>
      <div id={keyId} hidden={!expanded} className="answer">
        {expanded && (
          <>
            <div className="eyebrow">malicious events / file line numbers</div>
            <div className="answer-lines">
              <span>training &nbsp;{maliciousLines(training)}</span>
              <span>held-out &nbsp;{maliciousLines(heldOut)}</span>
            </div>
            <p className="muted">{example.review}</p>
          </>
        )}
      </div>
    </li>
  )
}

export default function ExampleLibrary({
  onLoad,
  hasFiles,
}: {
  onLoad: Select
  hasFiles: boolean
}) {
  return (
    <>
      <h1 className="library-title">
        example library
        <span className="cursor" aria-hidden="true">
          _
        </span>
      </h1>
      <p className="subtitle">
        load a synthetic advisory and both labelled logs. review the files before starting a run.
      </p>
      {hasFiles && (
        <p className="note">
          loading a case replaces your current selection. <a href="#/">[ keep files and return ]</a>
        </p>
      )}
      <section aria-label="example scenarios" className="library">
        <div className="case-head" aria-hidden="true">
          <span>scenarios / {num(examples.length)}</span>
          <span>training</span>
          <span>held-out</span>
        </div>
        <ol>
          {examples.map((example, i) => (
            <Scenario key={example.title} example={example} index={i + 1} onLoad={onLoad} />
          ))}
        </ol>
      </section>
    </>
  )
}
