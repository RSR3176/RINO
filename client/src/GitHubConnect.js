import { useState } from 'react';
import { api } from './api';

function GitHubConnect({ account, onChanged, onMessage }) {
  const [username, setUsername] = useState('');
  const [token, setToken] = useState('');
  const [busy, setBusy] = useState(false);

  const run = async (fn) => {
    setBusy(true);
    try {
      await fn();
    } catch (err) {
      onMessage({ type: 'err', text: err.message });
    } finally {
      setBusy(false);
    }
  };

  const connect = (e) => {
    e.preventDefault();
    run(async () => {
      const r = await api('/github/connect', {
        method: 'POST',
        body: { github_username: username || null, github_token: token || null },
      });
      setToken(''); // never keep the token in component state longer than needed
      setUsername('');
      onMessage({ type: 'ok', text: r.message });
      onChanged();
    });
  };

  const sync = () =>
    run(async () => {
      const r = await api('/github/sync', { method: 'POST' });
      onMessage({
        type: 'ok',
        text: `${r.message} (+${r.added} new, ${r.removed} removed)`,
      });
      onChanged();
    });

  const disconnect = () => {
    if (!window.confirm('Disconnect GitHub? Synced repos are removed from Rino (nothing changes on GitHub).')) return;
    run(async () => {
      await api('/github/disconnect', { method: 'DELETE' });
      onMessage({ type: 'ok', text: 'GitHub disconnected' });
      onChanged();
    });
  };

  const linked = account && account.connected;

  return (
    <section className="card">
      <h3>
        GitHub:{' '}
        {linked ? (
          <span className="ok">
            Linked (@{account.github_login}
            {account.has_token ? ', with token' : ', public only'})
          </span>
        ) : (
          <span className="muted">Not connected</span>
        )}
      </h3>

      {linked ? (
        <div className="row">
          <button onClick={sync} disabled={busy}>
            {busy ? 'Working...' : 'Re-sync'}
          </button>
          <button className="danger" onClick={disconnect} disabled={busy}>
            Disconnect
          </button>
          {account.last_synced_at && (
            <small className="muted">
              Last synced {new Date(account.last_synced_at).toLocaleString()}
            </small>
          )}
        </div>
      ) : (
        <form onSubmit={connect} className="row">
          <input
            type="text"
            placeholder="GitHub username (public repos)"
            value={username}
            onChange={(e) => setUsername(e.target.value)}
          />
          <input
            type="password"
            placeholder="Personal access token (private repos)"
            value={token}
            onChange={(e) => setToken(e.target.value)}
            autoComplete="off"
          />
          <button type="submit" disabled={busy || (!username && !token)}>
            {busy ? 'Connecting...' : 'Connect GitHub'}
          </button>
        </form>
      )}
    </section>
  );
}

export default GitHubConnect;
