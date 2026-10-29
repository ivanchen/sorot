import { useState } from "react";
import { useNavigate } from "react-router-dom";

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
    <div className="wrap">
      <form className="card center" onSubmit={onSubmit} style={{maxWidth: 380, marginTop: "12vh"}}>
        <h1 style={{marginBottom: 4}}>Sorot</h1>
        <p className="note" style={{marginTop: 0}}>
          Evidence-linked notes for your literature review.
        </p>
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
        {error ? <div className="error">{error}</div> : null}
        <p>
          <button className="primary" type="submit" style={{width: "100%"}}>
            Sign in
          </button>
        </p>
      </form>
    </div>
  );
}
