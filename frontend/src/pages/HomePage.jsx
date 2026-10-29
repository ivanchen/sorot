import {useCallback, useEffect, useRef, useState} from "react";
import {api} from "../api/client.js";
import AppShell from "../layouts/AppShell.jsx";
import LibraryView from "../views/LibraryView.jsx";
import AuditView from "../views/AuditView.jsx";
import BulkAuditView from "../views/BulkAuditView.jsx";
import SummaryView from "../views/SummaryView.jsx";

export default function HomePage() {
  const [username, setUsername] = useState("");
  const [libraryPage, setLibraryPage] = useState("project");
  const [view, setView] = useState("library");
  const [auditPaperId, setAuditPaperId] = useState(null);
  const [summaryPaper, setSummaryPaper] = useState(null);
  const [headerSubtitle, setHeaderSubtitle] = useState("");
  const [libraryKey, setLibraryKey] = useState(0);
  const initialNavSet = useRef(false);

  useEffect(() => {
    api("/api/me")
      .then((me) => setUsername(me.username))
      .catch(() => {});
  }, []);

  const goToPapers = useCallback(() => {
    setView("library");
    setLibraryPage("papers");
    setAuditPaperId(null);
    setSummaryPaper(null);
    setHeaderSubtitle("");
    setLibraryKey((k) => k + 1);
  }, []);

  const handleInitialNav = useCallback((page) => {
    if (initialNavSet.current) return;
    initialNavSet.current = true;
    setLibraryPage(page);
  }, []);

  function navigateSidebar(page) {
    setView("library");
    setLibraryPage(page);
    setAuditPaperId(null);
    setSummaryPaper(null);
    setHeaderSubtitle("");
  }

  function openPaper(paperId) {
    setAuditPaperId(paperId);
    setSummaryPaper(null);
    setView("audit");
    setHeaderSubtitle("");
    window.scrollTo(0, 0);
  }

  function finishAudit(paper) {
    setSummaryPaper(paper);
    setView("summary");
    setHeaderSubtitle(paper.title || paper.filename || "");
    window.scrollTo(0, 0);
  }

  async function logout() {
    await fetch("/api/logout", {method: "POST", credentials: "include"});
    window.location.href = "/login";
  }

  function onHome(event) {
    event.preventDefault();
    goToPapers();
  }

  const sidebarActive = view === "library" ? libraryPage : "papers";

  return (
    <AppShell
      username={username}
      onHome={onHome}
      onLogout={logout}
      activePage={sidebarActive}
      onNavigate={navigateSidebar}
      headerSubtitle={headerSubtitle}
    >
      {view === "library" && libraryPage === "queue" ? (
        <BulkAuditView onOpenPaper={openPaper} />
      ) : null}
      {view === "library" && libraryPage !== "queue" ? (
        <LibraryView
          key={libraryKey}
          page={libraryPage}
          onPageChange={setLibraryPage}
          onInitialNav={handleInitialNav}
          onOpenPaper={openPaper}
        />
      ) : null}
      {view === "audit" && auditPaperId != null ? (
        <AuditView
          paperId={auditPaperId}
          onBackToLibrary={goToPapers}
          onFinish={finishAudit}
          onPaperMeta={(paper) => setHeaderSubtitle(paper.title || paper.filename || "")}
        />
      ) : null}
      {view === "summary" && summaryPaper ? (
        <SummaryView
          paper={summaryPaper}
          onBackToAudit={() => {
            setView("audit");
            setHeaderSubtitle(summaryPaper.title || summaryPaper.filename || "");
          }}
          onBackToLibrary={goToPapers}
        />
      ) : null}
    </AppShell>
  );
}
