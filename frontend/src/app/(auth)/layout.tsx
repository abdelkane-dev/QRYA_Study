import { Logo } from "@/components/logo";

const STEPS = [
  { title: "Importez vos cours", text: "PDF, Word, PowerPoint ou texte : QRYA les découpe en passages réutilisables." },
  { title: "Générez vos supports", text: "QCM, vrai ou faux, questions ouvertes, cartes de révision ou résumé, à partir de vos propres documents." },
  { title: "Révisez et mesurez", text: "Chaque réponse est corrigée, expliquée et reliée à sa source dans le cours." },
];

export default function AuthLayout({ children }: { children: React.ReactNode }) {
  return (
    <div className="min-h-dvh lg:grid lg:grid-cols-[minmax(0,1fr)_minmax(0,1.1fr)]">
      <aside className="relative hidden flex-col justify-between overflow-hidden bg-ink px-12 py-12 text-white lg:flex">
        <Logo tone="light" />
        <div className="max-w-md">
          <p className="font-display text-[2.1rem] font-extrabold leading-[1.12] tracking-tight text-white">
            Vos cours deviennent des séances de révision.
          </p>
          <ol className="mt-10 space-y-6">
            {STEPS.map((s, i) => (
              <li key={s.title} className="grid grid-cols-[2rem_1fr] gap-4">
                <span className="tabular grid size-8 place-items-center rounded-full border border-white/25 font-display text-sm font-bold text-[#a9c0ff]">
                  {i + 1}
                </span>
                <div>
                  <p className="font-semibold text-white">{s.title}</p>
                  <p className="mt-0.5 text-sm leading-relaxed text-[#b4c2dc]">{s.text}</p>
                </div>
              </li>
            ))}
          </ol>
        </div>
        <p className="text-xs text-[#8ea0c2]">Projet QRYA Study Studio, Master 1 Data Science, UIE.</p>
      </aside>
      <main className="flex min-h-dvh flex-col justify-center px-5 py-10 sm:px-10">
        <div className="mx-auto w-full max-w-sm">
          <div className="mb-10 lg:hidden">
            <Logo />
          </div>
          {children}
        </div>
      </main>
    </div>
  );
}
