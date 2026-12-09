export default function LogoPage() {
  const projects = [
    { name: "DirCo",       color: "#0055FF" },
    { name: "DirHaven RP", color: "#FF2222" },
    { name: "DirHaven App",color: "#00DD88" },
    { name: "DirMegle",    color: "#FF5500" },
    { name: "Medaled",     color: "#FFD700" },
    { name: "Agentis",     color: "#7C3AED" },
    { name: "Vintinuum",   color: "#F0287A" },
  ];

  return (
    <div style={{ minHeight: "70vh", display: "flex", flexDirection: "column", alignItems: "center", justifyContent: "center", padding: "clamp(16px,5vw,40px)" }}>
      <div style={{ fontFamily: "var(--font-mono), monospace", fontSize: 12, letterSpacing: "0.22em", textTransform: "uppercase", color: "var(--muted)", marginBottom: 16 }}>
        DirCo Media OS · Identity
      </div>

      {/* Logo — large */}
      <div style={{ position: "relative", marginBottom: 48 }}>
        <div style={{
          position: "absolute", inset: -60,
          background: "radial-gradient(ellipse at center, rgba(0,85,255,0.12), transparent 70%)",
          pointerEvents: "none",
        }} />
        <img src="/dirco-logo.svg" alt="DirCo Media OS" style={{ width: "min(320px,70vw)", height: "auto", position: "relative" }} />
      </div>

      {/* Wordmark */}
      <div style={{ fontFamily: "var(--font-display), sans-serif", fontSize: 52, color: "var(--ink)", letterSpacing: "0.1em", marginBottom: 6 }}>
        DIRCO MEDIA
      </div>
      <div style={{ fontFamily: "var(--font-mono), monospace", fontSize: 10, letterSpacing: "0.3em", textTransform: "uppercase", color: "var(--muted)", marginBottom: 56 }}>
        Automated Content OS
      </div>

      {/* Color legend */}
      <div style={{ display: "flex", gap: 20, flexWrap: "wrap", justifyContent: "center" }}>
        {projects.map(p => (
          <div key={p.name} style={{ display: "flex", alignItems: "center", gap: 8 }}>
            <div style={{ width: 8, height: 8, borderRadius: "50%", background: p.color, border: "1px solid var(--rule)" }} />
            <span style={{ fontFamily: "var(--font-mono), monospace", fontSize: 12, letterSpacing: "0.16em", textTransform: "uppercase", color: "var(--muted)" }}>{p.name}</span>
          </div>
        ))}
      </div>

      {/* Size variants */}
      <div style={{ marginTop: 64, display: "flex", alignItems: "center", gap: "clamp(8px,3vw,32px)" }}>
        <img src="/dirco-logo.svg" alt="" style={{ width: 80, height: 80 }} />
        <img src="/dirco-logo.svg" alt="" style={{ width: 48, height: 48 }} />
        <img src="/dirco-logo.svg" alt="" style={{ width: 32, height: 32 }} />
        <img src="/dirco-logo.svg" alt="" style={{ width: 20, height: 20 }} />
        <img src="/dirco-logo.svg" alt="" style={{ width: 14, height: 14 }} />
      </div>
      <div style={{ fontFamily: "var(--font-mono), monospace", fontSize: 12, letterSpacing: "0.18em", textTransform: "uppercase", color: "var(--muted)", marginTop: 12 }}>
        320 · 80 · 48 · 32 · 20 · 14
      </div>
    </div>
  );
}
