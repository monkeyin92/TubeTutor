import { ArrowDown, ArrowRight } from 'lucide-react';
import type { KnowledgeMap, ModuleDetail } from '../types/course';

interface CourseKnowledgeMapProps {
  knowledgeMap?: KnowledgeMap;
  modules: ModuleDetail[];
  onSelectModule: (moduleId: number) => void;
}

export function CourseKnowledgeMap({
  knowledgeMap,
  modules,
  onSelectModule,
}: CourseKnowledgeMapProps) {
  const groups = knowledgeMap?.groups || [];
  if (groups.length === 0) return null;

  return (
    <section className="my-8">
      <div className="mb-4 flex items-center justify-between">
        <h2 className="font-serif text-xl font-bold" style={{ color: 'var(--ink)' }}>
          {knowledgeMap?.title || '全课知识脉络'}
        </h2>
        <span className="text-xs" style={{ color: 'var(--ink-muted)' }}>
          点击任意卡片直达对应章节
        </span>
      </div>

      <div className="space-y-3">
        {groups.map((grp, gIdx) => (
          <div key={gIdx}>
            <div
              className="rounded-xl border p-4"
              style={{ borderColor: 'var(--border-strong)', backgroundColor: 'var(--bg-elevated)' }}
            >
              <div className="mb-3 flex items-center gap-2">
                <span
                  className="inline-flex h-6 w-6 items-center justify-center rounded-full font-mono text-xs font-bold text-white"
                  style={{ backgroundColor: 'var(--accent)' }}
                >
                  {gIdx + 1}
                </span>
                <span className="text-sm font-semibold" style={{ color: 'var(--ink)' }}>
                  {grp.name}
                </span>
              </div>

              <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
                {grp.nodes.map((node, nIdx) => {
                  const targetMod = modules.find((m) => m.module_index === node.module_index);
                  return (
                    <button
                      key={nIdx}
                      type="button"
                      onClick={() => targetMod && onSelectModule(targetMod.id)}
                      className="group flex flex-col rounded-xl border p-4 text-left transition-[border-color,box-shadow,transform] duration-150 hover:-translate-y-0.5 hover:border-[#1448a8]"
                      style={{
                        borderColor: 'var(--border)',
                        backgroundColor: 'var(--bg-sheet)',
                      }}
                    >
                      <div className="flex w-full items-start justify-between gap-2">
                        <span className="text-[15px] font-semibold leading-snug" style={{ color: 'var(--ink)' }}>
                          {node.title}
                        </span>
                        <ArrowRight
                          className="mt-1 h-3.5 w-3.5 shrink-0 opacity-40 transition-transform group-hover:translate-x-0.5 group-hover:opacity-100"
                          style={{ color: 'var(--accent)' }}
                        />
                      </div>
                      {node.summary && (
                        <p className="mt-1.5 text-[13.5px] leading-relaxed" style={{ color: 'var(--ink-secondary)' }}>
                          {node.summary}
                        </p>
                      )}
                      {targetMod && (
                        <span className="mt-2 font-mono text-[11px]" style={{ color: 'var(--ink-muted)' }}>
                          第 {targetMod.module_index + 1} 节
                        </span>
                      )}
                    </button>
                  );
                })}
              </div>
            </div>

            {gIdx < groups.length - 1 && (
              <div className="flex justify-center py-1.5">
                <ArrowDown className="h-5 w-5" style={{ color: 'var(--accent)' }} />
              </div>
            )}
          </div>
        ))}
      </div>
    </section>
  );
}
