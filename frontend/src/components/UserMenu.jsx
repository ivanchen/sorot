import {useEffect, useRef, useState} from "react";
import {Link} from "react-router-dom";

export default function UserMenu({username, onLogout}) {
  const [open, setOpen] = useState(false);
  const menuRef = useRef(null);
  const initial = username?.trim()?.[0]?.toUpperCase() || "U";

  useEffect(() => {
    function onPointerDown(event) {
      if (!menuRef.current?.contains(event.target)) setOpen(false);
    }

    function onKeyDown(event) {
      if (event.key === "Escape") setOpen(false);
    }

    document.addEventListener("pointerdown", onPointerDown);
    document.addEventListener("keydown", onKeyDown);
    return () => {
      document.removeEventListener("pointerdown", onPointerDown);
      document.removeEventListener("keydown", onKeyDown);
    };
  }, []);

  return (
    <div className="user-menu" ref={menuRef}>
      <button
        type="button"
        className="user-menu-trigger"
        aria-haspopup="menu"
        aria-expanded={open}
        onClick={() => setOpen((value) => !value)}
      >
        <span className="user-avatar" aria-hidden="true">{initial}</span>
        <span className="user-menu-name">{username}</span>
        <svg aria-hidden="true" viewBox="0 0 16 16" fill="none">
          <path d="m4 6 4 4 4-4" />
        </svg>
      </button>
      {open ? (
        <div className="user-menu-popover" role="menu" aria-label="User menu">
          <div className="user-menu-heading">
            <span className="user-avatar" aria-hidden="true">{initial}</span>
            <span>
              <b>{username}</b>
              <small>Account settings</small>
            </span>
          </div>
          <div className="user-menu-divider" />
          <Link
            to="/documentations"
            className="user-menu-item"
            role="menuitem"
            onClick={() => setOpen(false)}
          >
            Documentation
          </Link>
          <Link
            to="/evals"
            className="user-menu-item"
            role="menuitem"
            onClick={() => setOpen(false)}
          >
            Evals &amp; traces
          </Link>
          <Link
            to="/settings/ai-prompts"
            className="user-menu-item"
            role="menuitem"
            onClick={() => setOpen(false)}
          >
            AI prompts
          </Link>
          <Link
            to="/settings/grokbot-api"
            className="user-menu-item"
            role="menuitem"
            onClick={() => setOpen(false)}
          >
            Grokbot API
          </Link>
          <div className="user-menu-divider" />
          <button
            type="button"
            className="user-menu-item user-menu-signout"
            role="menuitem"
            onClick={() => {
              setOpen(false);
              onLogout();
            }}
          >
            Sign out
          </button>
        </div>
      ) : null}
    </div>
  );
}
