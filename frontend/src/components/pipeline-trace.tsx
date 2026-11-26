import { Badge, EmptyState, InlineAlert, ProgressBar, SectionCard } from "@/components/ui";
import { faDate, faDuration, faNumber, labelOf, STATUS_LABELS, statusTone } from "@/lib/format";
import type { PipelineTrace, TraceEntry } from "@/lib/types";

const STAGE_ORDER = ["discovery", "research", "content_generation", "quality_check"];

export function PipelineTracePanel({ trace }: { trace: PipelineTrace }) {
  const entries = [...trace.entries].sort(
    (a, b) => STAGE_ORDER.indexOf(a.stage) - STAGE_ORDER.indexOf(b.stage),
  );

  return (
    <SectionCard
      title="ردیابی عامل‌ها"
      description="ورودی، خروجی و ابزارهای هر عامل در آخرین اجرای هر مرحله."
    >
      {entries.length === 0 ? (
        <EmptyState
          title="ردیابی‌ای ثبت نشده"
          description="پس از شروع اولین جریان، ورودی و خروجی عامل‌ها همین‌جا نمایش داده می‌شود."
        />
      ) : (
        <div className="trace-list">
          {entries.map((entry, index) => (
            <TraceRow key={entry.workflow_id} entry={entry} index={index} />
          ))}
        </div>
      )}
    </SectionCard>
  );
}

export function ActiveAgentHero({ trace }: { trace: PipelineTrace }) {
  const agent = trace.active_agent;
  if (!agent) {
    return (
      <div className="agent-hero is-idle">
        <div className="agent-mark" aria-hidden="true">
          ◌
        </div>
        <div>
          <p className="eyebrow">عامل فعال</p>
          <h2>در حال حاضر عاملی اجرا نمی‌شود</h2>
          <p className="muted small">با شروع هر مرحله، ورودی‌ها، خروجی‌ها و ابزارهای آن در همین نما زنده می‌شود.</p>
        </div>
        <Badge tone="neutral">بی‌کار</Badge>
      </div>
    );
  }

  return (
    <div className="agent-hero is-active">
      <div className="agent-mark" aria-hidden="true">
        ✦
      </div>
      <div className="agent-hero-body">
        <p className="eyebrow">عامل فعال · {agent.agent}</p>
        <h2>{agent.agent_label}</h2>
        <p className="muted small">
          {agent.current_step ? `گام جاری: ${agent.current_step}` : "در حال آماده‌سازی گام بعدی"}
        </p>
        <ProgressBar current={agent.progress} total={100} tone="sky" />
      </div>
      <div className="agent-hero-meta">
        <Badge tone={statusTone(agent.status)}>{labelOf(STATUS_LABELS, agent.status)}</Badge>
        <span className="mono small">{faNumber(agent.progress)}٪</span>
        <span className="muted tiny">شروع: {faDate(agent.started_at)}</span>
      </div>
    </div>
  );
}

function TraceRow({ entry, index }: { entry: TraceEntry; index: number }) {
  return (
    <article className={`trace-row tone-${statusTone(entry.status)}`}>
      <div className="trace-rail" aria-hidden="true">
        <span className="trace-index">{faNumber(index + 1)}</span>
      </div>
      <div className="trace-body">
        <div className="trace-head">
          <div>
            <div className="trace-agent-line">
              <strong>{entry.agent_label}</strong>
              <span className="mono tiny muted">{entry.agent}</span>
            </div>
            <p className="muted small">{entry.description}</p>
          </div>
          <div className="trace-head-meta">
            <Badge tone={statusTone(entry.status)}>{labelOf(STATUS_LABELS, entry.status)}</Badge>
            <span className="mono small">{faNumber(entry.progress)}٪</span>
            <span className="muted tiny">{faDuration(entry.duration_seconds)}</span>
          </div>
        </div>

        <div className="trace-columns">
          <TraceFacts title="ورودی‌ها" items={entry.inputs} />
          <TraceFacts title="خروجی‌ها" items={entry.outputs} />
        </div>

        {entry.tool_calls.length > 0 ? (
          <div className="trace-tools">
            <span className="muted tiny">ابزارها</span>
            <div className="tool-chip-row">
              {entry.tool_calls.map((tool, toolIndex) => (
                <span key={`${entry.workflow_id}-${tool.name}-${toolIndex}`} className={`tool-chip tone-${tool.status}`}>
                  <strong>{tool.label}</strong>
                  <span className="tiny">{tool.detail}</span>
                  {typeof tool.count === "number" ? <span className="mono tiny">{faNumber(tool.count)}</span> : null}
                </span>
              ))}
            </div>
          </div>
        ) : null}

        {entry.tool_executions.length > 0 ? (
          <div className="trace-tools">
            <span className="muted tiny">ثبت فراخوانی‌ها</span>
            <div className="table-wrap">
              <table className="data-table">
                <thead>
                  <tr>
                    <th scope="col">ابزار</th>
                    <th scope="col">ارائه‌دهنده</th>
                    <th scope="col">فراخوانی</th>
                    <th scope="col">خطا</th>
                    <th scope="col">میانگین</th>
                    <th scope="col">حداکثر</th>
                    <th scope="col">تلاش مجدد</th>
                  </tr>
                </thead>
                <tbody>
                  {entry.tool_executions.map((tool) => (
                    <tr key={`${entry.workflow_id}-${tool.name}-${tool.provider ?? "all"}`}>
                      <td className="small">{tool.label}</td>
                      <td className="small mono">{tool.provider ?? "—"}</td>
                      <td className="mono small">{faNumber(tool.count)}</td>
                      <td className="mono small">{tool.errors > 0 ? faNumber(tool.errors) : "—"}</td>
                      <td className="mono small">{`${faNumber(Math.round(tool.avg_duration_ms))}ms`}</td>
                      <td className="mono small">{`${faNumber(Math.round(tool.max_duration_ms))}ms`}</td>
                      <td className="mono small">{tool.retries > 0 ? faNumber(tool.retries) : "—"}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>
        ) : null}

        {entry.error ? <InlineAlert tone="error" title="خطای عامل">{entry.error}</InlineAlert> : null}
      </div>
    </article>
  );
}

function TraceFacts({ title, items }: { title: string; items: TraceEntry["inputs"] }) {
  return (
    <div className="trace-facts">
      <span className="muted tiny">{title}</span>
      <div className="trace-fact-grid">
        {items.length === 0 ? <span className="muted small">—</span> : null}
        {items.map((item) => (
          <div className="trace-fact" key={`${title}-${item.label}`}>
            <span>{item.label}</span>
            <strong>{item.value}</strong>
          </div>
        ))}
      </div>
    </div>
  );
}
