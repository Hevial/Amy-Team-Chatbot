import { WelcomeMascot } from "@/components/welcome-mascot"

/** Two soft violet glows at the top of the page, behind the welcome screen. */
export function Aurora() {
  return (
    <div
      aria-hidden="true"
      className="pointer-events-none absolute inset-x-0 top-0 h-96 overflow-hidden"
    >
      <div className="absolute -top-30 left-[18%] h-80 w-130 rounded-full bg-aurora-1 blur-[70px]" />
      <div className="absolute -top-22 right-[14%] h-70 w-105 rounded-full bg-aurora-2 blur-[70px]" />
    </div>
  )
}

/** What a new conversation shows: Amy with her headset, alive, and a greeting. */
export function WelcomeScreen() {
  return (
    <div className="flex flex-1 animate-in flex-col items-center justify-center gap-4 px-4 text-center duration-700 ease-out fade-in slide-in-from-bottom-4">
      <WelcomeMascot className="size-36" />
      <h1 className="text-brand pb-1 text-4xl font-bold tracking-tight md:text-5xl">
        Hi, I'm Amy
      </h1>
      <p className="max-w-md text-lg text-muted-foreground">
        Your AI Assistant Coach. How can I help you and the team today?
      </p>
    </div>
  )
}
