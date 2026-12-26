import { useRef } from 'react'
import { useApi, useLeads, useStatus } from '../lib/api'
import { pair } from '../lib/pair'
import { useNear } from '../lib/progress'
import { useMedia } from '../lib/state'
import type { CaseFile, Evaluation } from '../lib/types'
import { Duel, Footer, Hero, Steps } from './Chapters'

/** The question, one real answer, and how it is reached. Every value comes from the active dataset or the saved evaluation. */
export default function Home() {
  const { data: status, error } = useStatus(), { data: queue } = useLeads(), rest = useRef<HTMLDivElement>(null), near = useNear(rest), two = queue ? pair(queue.leads) : null
  const c = useApi<CaseFile>(near && two ? `/api/cases/${two.odd.case_id}` : null).data ?? null, e = useApi<Evaluation>(near ? '/api/evaluation' : null).data ?? null
  const calm = useMedia('(prefers-reduced-motion: reduce)'), roomy = useMedia('(min-width: 900px) and (min-height: 600px)'), motion = roomy && !calm
  return <>
    <main id="main" className={motion ? 'story moving' : 'story still'}>
      <Hero motion={motion} offline={!!error} status={status} id={two?.odd.case_id} />
      <div ref={rest}>
        {two?.usual && <Duel motion={motion} odd={two.odd} usual={two.usual} />}
        <Steps c={c} e={e} />
      </div>
    </main>
    <Footer />
  </>
}
