// The award criteria and their weights. Its own module: recharts (~100 kB) loads with this tab only.
import { Bar, BarChart, Cell, ResponsiveContainer, Tooltip as RTooltip, XAxis, YAxis } from 'recharts'
import { awardCriteria } from '@/lib/format'
import type { TenderDetail } from '@/lib/types'
import { CiteButton } from './tender'
import { cn } from './ui'

export default function AwardChart({ d, height = 180 }: { d: TenderDetail; height?: number }) {
  const data = awardCriteria(d.fields.award_criteria?.value)
  if (!data.length) return <p className="text-sm text-muted-foreground">Los pliegos no ponderan los criterios.</p>
  return (
    <div>
      <div style={{ height: Math.max(height, data.length * 34) }}>
        <ResponsiveContainer width="100%" height="100%">
          <BarChart data={data} layout="vertical" margin={{ left: 0, right: 24, top: 4, bottom: 4 }}>
            <XAxis type="number" hide domain={[0, 'dataMax']} />
            <YAxis type="category" dataKey="name" hide />
            <RTooltip cursor={{ fill: 'var(--muted)' }} contentStyle={{ background: 'var(--card)', border: '1px solid var(--border)', borderRadius: 10, fontSize: 12 }} formatter={(v) => [`${String(v)} puntos`, 'Peso']} />
            <Bar dataKey="weight" radius={[0, 6, 6, 0]} barSize={16} label={{ position: 'right', fontSize: 12, fill: 'var(--foreground)' }}>
              {data.map((x, i) => (
                <Cell key={i} fill={/precio|econ[oó]mic|oferta econ/i.test(x.name) ? 'var(--primary)' : 'var(--seal)'} />
              ))}
            </Bar>
          </BarChart>
        </ResponsiveContainer>
      </div>
      <ul className="mt-2 space-y-1 text-[13px]">
        {data.map((x) => (
          <li key={x.name} className="flex gap-2">
            <span className={cn('mt-1.5 size-2 shrink-0 rounded-sm', /precio|econ[oó]mic|oferta econ/i.test(x.name) ? 'bg-primary' : 'bg-seal')} />
            <span className="flex-1">{x.name}</span>
            <span className="font-medium tabular">{x.weight}</span>
          </li>
        ))}
      </ul>
      <p className="mt-2 flex items-center gap-3 text-[11px] text-muted-foreground">
        <span className="inline-flex items-center gap-1"><span className="size-2 rounded-sm bg-primary" /> precio</span>
        <span className="inline-flex items-center gap-1"><span className="size-2 rounded-sm bg-seal" /> otros criterios</span>
        <CiteButton c={d.fields.award_criteria?.citation ?? null} />
      </p>
    </div>
  )
}
