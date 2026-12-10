import { LockKeyhole } from 'lucide-react'

export function Brand({ light = false }: { light?: boolean }) {
  return (
    <div className="flex items-center gap-3">
      <div className={`grid h-9 w-9 place-items-center rounded-xl ${light ? 'bg-white/10 text-white' : 'bg-ink text-white'}`}>
        <LockKeyhole size={17} />
      </div>
      <div>
        <div className={`text-[15px] font-bold tracking-[.1em] ${light ? 'text-white' : 'text-ink'}`}>GHOST PAPER</div>
        <div className={`text-[10px] tracking-wide ${light ? 'text-slate-400' : 'text-muted'}`}>EXAM OPERATIONS</div>
      </div>
    </div>
  )
}
