import { useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import BrandMark from "../components/BrandMark.jsx";

export default function LoginPage() {
  const navigate = useNavigate();
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState("");

  async function onSubmit(event) {
    event.preventDefault();
    setError("");
    const response = await fetch("/api/login", {
      method: "POST",
      credentials: "include",
      headers: {"Content-Type": "application/json"},
      body: JSON.stringify({username: username.trim(), password}),
    });
    if (response.ok) {
      navigate("/projects", {replace: true});
      return;
    }
    const data = await response.json().catch(() => ({}));
    setError(data.detail || "Sign in failed");
  }

  return (
    <main className="login-page">
      <Link className="landing-brand login-brand" to="/" aria-label="Back to SOROT home">
        <BrandMark size={40} />
        <span>SOROT</span>
      </Link>
      <section className="login-panel">
        <div className="login-panel-intro">
          <span className="landing-eyebrow">Your research workspace</span>
          <h1>Welcome back.</h1>
          <p>Sign in to continue organizing papers and reviewing evidence.</p>
        </div>
        <form onSubmit={onSubmit}>
          <label htmlFor="username">Username</label>
          <input
            id="username"
            type="text"
            autoComplete="username"
            required
            value={username}
            onChange={(e) => setUsername(e.target.value)}
          />
          <label htmlFor="password">Password</label>
          <input
            id="password"
            type="password"
            autoComplete="current-password"
            required
            value={password}
            onChange={(e) => setPassword(e.target.value)}
          />
          {error ? <div className="error" role="alert">{error}</div> : null}
          <button className="primary login-submit" type="submit">
            Sign in <span aria-hidden="true">→</span>
          </button>
        </form>
        <Link className="login-back-link" to="/">← Back to SOROT</Link>
      </section>
      <p className="login-footnote">Your evidence, notes, and review decisions in one place.</p>
    </main>
  );
}
