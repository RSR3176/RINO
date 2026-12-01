import { useCallback, useEffect, useState } from 'react';
import { api } from './api';
import GitHubConnect from './GitHubConnect';
import RepoCard from './RepoCard';

function HomePage({ session, onLogout, onRefresh }) {
  const [repos, setRepos] = useState([]);
  const [total, setTotal] = useState(0);
  const [account, setAccount] = useState(null);
  const [q, setQ] = useState('');
  const [filter, setFilter] = useState('');
  const [loading, setLoading] = useState(true);
  const [busyId, setBusyId] = useState(null);
  const [notice, setNotice] = useState(null); // { type: 'ok' | 'err', text }
  const [addRef, setAddRef] = useState('');
  const [adding, setAdding] = useState(false);
  const [checkingAll, setCheckingAll] = useState(false);
  const [now, setNow] = useState(Date.now());

  // keep the "expires in" label fresh
  useEffect(() => {
    const t = setInterval(() => setNow(Date.now()), 15000);
    return () => clearInterval(t);
  }, []);

  const loadAccount = useCallback(async () => {
    try {
      setAccount(await api('/github/account'));
    } catch (err) {
      setNotice({ type: 'err', text: err.message });
    }
  }, []);

  const loadRepos = useCallback(async () => {
    try {
      const params = new URLSearchParams();
      if (q.trim()) params.set('q', q.trim());
      if (filter) params.set('readiness', filter);
      const data = await api(`/repos?${params}`);
      setRepos(data.items);
      setTotal(data.total);
    } catch (err) {
      setNotice({ type: 'err', text: err.message });
    } finally {
      setLoading(false);
    }
  }, [q, filter]);

  useEffect(() => {
    loadAccount();
  }, [loadAccount]);

  // debounce the search box
  useEffect(() => {
    const t = setTimeout(loadRepos, 250);
    return () => clearTimeout(t);
  }, [loadRepos]);

  const refreshAll = () => {
    loadAccount();
    loadRepos();
  };

  const replaceRepo = (updated) =>
    setRepos((list) => list.map((r) => (r.id === updated.id ? updated : r)));

  // ---- per-repo actions ----
  const handleCheck = async (repo) => {
    setBusyId(repo.id);
    try {
      replaceRepo(await api(`/repos/${repo.id}/readiness/check`, { method: 'POST' }));
      setNotice(null);
    } catch (err) {
      setNotice({ type: 'err', text: `${repo.full_name}: ${err.message}` });
    } finally {
      setBusyId(null);
    }
  };

  const handleSave = async (repo, patch) => {
    setBusyId(repo.id);
    try {
      replaceRepo(await api(`/repos/${repo.id}`, { method: 'PATCH', body: patch }));
      setNotice({ type: 'ok', text: `Saved ${repo.full_name}` });
      return true;
    } catch (err) {
      setNotice({ type: 'err', text: err.message });
      return false;
    } finally {
      setBusyId(null);
    }
  };

  const handleDelete = async (repo) => {
    if (!window.confirm(`Remove ${repo.full_name} from Rino? The GitHub repository is not touched.`)) return;
    setBusyId(repo.id);
    try {
      await api(`/repos/${repo.id}`, { method: 'DELETE' });
      setNotice({ type: 'ok', text: `Removed ${repo.full_name}` });
      await loadRepos();
    } catch (err) {
      setNotice({ type: 'err', text: err.message });
    } finally {
      setBusyId(null);
    }
  };

  // ---- toolbar actions ----
  const handleAdd = async (e) => {
    e.preventDefault();
    setAdding(true);
    try {
      const r = await api('/repos', { method: 'POST', body: { repo: addRef } });
      setAddRef('');
      setNotice({ type: 'ok', text: `Added ${r.full_name}` });
      await loadRepos();
    } catch (err) {
      setNotice({ type: 'err', text: err.message });
    } finally {
      setAdding(false);
    }
  };

  const handleCheckAll = async () => {
    setCheckingAll(true);
    try {
      const r = await api('/repos/readiness/check-all', { method: 'POST' });
      setNotice({
        type: r.failed ? 'err' : 'ok',
        text: r.failed
          ? `Checked ${r.checked}, ${r.failed} failed: ${r.error}`
          : `Checked ${r.checked} repositories`,
      });
      await loadRepos();
    } catch (err) {
      setNotice({ type: 'err', text: err.message });
    } finally {
      setCheckingAll(false);
    }
  };

  const handleExtend = async () => {
    try {
      await onRefresh();
      setNotice({ type: 'ok', text: 'Session extended' });
    } catch (err) {
      setNotice({ type: 'err', text: err.message });
    }
  };

  const minsLeft = Math.max(0, Math.ceil((new Date(session.expires_at) - now) / 60000));
  const count = (s) => repos.filter((r) => r.readiness.state === s).length;

  return (
    <div className="home">
      <header className="topbar">
        <h2>Welcome, {session.username}</h2>
        <div className="row">
          <small className="muted" title={`Hard limit: ${new Date(session.session_expires_at).toLocaleString()}`}>
            Session expires in {minsLeft} min
          </small>
          <button onClick={handleExtend}>Extend</button>
          <button onClick={onLogout}>Logout</button>
        </div>
      </header>

      <GitHubConnect account={account} onChanged={refreshAll} onMessage={setNotice} />

      {notice && <p className={`msg ${notice.type === 'ok' ? 'msg-ok' : 'msg-err'}`}>{notice.text}</p>}

      <section>
        <div className="list-head">
          <h3>Repositories ({total})</h3>
          <small className="muted">
            {count('ready')} ready · {count('not_ready')} not ready · {count('unknown')} unchecked
          </small>
        </div>

        <div className="row toolbar">
          <input
            type="search"
            placeholder="Search repos..."
            value={q}
            onChange={(e) => setQ(e.target.value)}
          />
          <select value={filter} onChange={(e) => setFilter(e.target.value)}>
            <option value="">All</option>
            <option value="ready">Ready</option>
            <option value="not_ready">Not ready</option>
            <option value="unknown">Not checked</option>
          </select>
          <button onClick={handleCheckAll} disabled={checkingAll || total === 0}>
            {checkingAll ? 'Checking...' : 'Check unchecked'}
          </button>
        </div>

        <form className="row toolbar" onSubmit={handleAdd}>
          <input
            type="text"
            placeholder="Add a repo: owner/name or GitHub URL"
            value={addRef}
            onChange={(e) => setAddRef(e.target.value)}
            required
          />
          <button type="submit" disabled={adding}>{adding ? 'Adding...' : 'Add'}</button>
        </form>

        {loading ? (
          <p>Loading repositories...</p>
        ) : repos.length === 0 ? (
          <p className="muted">
            {q || filter
              ? 'No repositories match.'
              : 'No repositories yet. Connect GitHub above, or add one by name.'}
          </p>
        ) : (
          <ul className="repos">
            {repos.map((repo) => (
              <RepoCard
                key={repo.id}
                repo={repo}
                busy={busyId === repo.id}
                onCheck={handleCheck}
                onSave={handleSave}
                onDelete={handleDelete}
              />
            ))}
          </ul>
        )}
      </section>
    </div>
  );
}

export default HomePage;
