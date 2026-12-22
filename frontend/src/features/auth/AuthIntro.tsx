import { Brand, ThemeSwitch } from "@/components/layout/AppShell";
import { HospitalArt } from "@/components/layout/HospitalArt";

export function AuthIntro({ invite = false }: { invite?: boolean }) {
  return (
    <section className="auth-intro">
      <div>
        <Brand />
        <ThemeSwitch />
      </div>
      <h1>{invite ? "Join your hospital team." : "Your hospital schedule, in one place."}</h1>
      <p>
        {invite
          ? "Use the single-use invitation sent by your administrator."
          : "Check your next duty, request leave and coordinate shift changes with your team."}
      </p>
      <HospitalArt />
    </section>
  );
}
