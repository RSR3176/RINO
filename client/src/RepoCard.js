import { useState } from 'react';

const BADGE = {
  ready: { cls: 'badge-ok', label: 'Ready' },
  not_ready: { cls: 'badge-bad', label: 'Not ready' },
  unknown: { cls: 'badge-idle', label: 'Not checked' },
};

function RepoCard({ repo, busy, onCheck, onSave, onDelete }) {
  const [editing, setEditing] = useState(false);
  const [showChecks, setShowChecks] = useState(false);
  const [branch, setBranch] = useState(repo.branch);
  const [description, setDescription] = useState(repo.description || '');
  const [status, setStatus] = useState(repo.status);

  const badge = BADGE[repo.readiness.state] || BADGE.unknown;
  const checks = repo.readiness.checks;

  const startEdit = () => {
    setBranch(repo.branch);
    setDescription(repo.description || '');
    setStatus(repo.status);
    setEditing(true);
  };

  const save = async (e) => {
    e.preventDefault();
    const ok = await onSave(repo, { branch: branch.trim(), description, status });
    if (ok) setEditing(false);
  };

  return (
    <li className="repo">
      <div className="repo-main">
        <div className="repo-title">
          <a href={repo.url} target="_blank" rel="noreferrer">
            <strong>{repo.full_name}</strong>
          </a>
          {repo.is_private && <span className="tag">private</span>}
          {repo.is_archived && <span className="tag tag-warn">archived</span>}
          {repo.status === 'Paused' && <span className="tag">paused</span>}
          {repo.source === 'manual' && <span className="tag">added manually</span>}
        </div>
        {repo.description && <div className="muted">{repo.description}</div>}
        <small className="muted">
          branch: <code>{repo.branch}</code>
          {repo.branch !== repo.default_branch && <> (GitHub default: {repo.default_branch})</>}
          {repo.language && <> · {repo.language}</>}
        </small>
      </div>

      <div className="repo-side">
        <button
          className={`badge ${badge.cls}`}
          onClick={() => checks.length && setShowChecks(!showChecks)}
          title={
            repo.readiness.checked_at
              ? `Checked ${new Date(repo.readiness.checked_at).toLocaleString()}`
              : 'Click "Check" to ask GitHub'
          }
        >
          {badge.label}
        </button>
        <div className="row">
          <button onClick={() => onCheck(repo)} disabled={busy}>
            {busy ? '...' : 'Check'}
          </button>
          <button onClick={startEdit} disabled={busy}>Edit</button>
          <button className="danger" onClick={() => onDelete(repo)} disabled={busy}>Delete</button>
        </div>
      </div>

      {showChecks && checks.length > 0 && (
        <ul className="checks">
          {checks.map((c) => (
            <li key={c.name} className={c.passed ? 'ok' : c.required ? 'bad' : 'warn'}>
              {c.passed ? '✓' : c.required ? '✗' : '!'} {c.detail}
              {!c.required && <small className="muted"> (advisory)</small>}
            </li>
          ))}
        </ul>
      )}

      {editing && (
        <form className="edit" onSubmit={save}>
          <label>
            Working branch
            <input value={branch} onChange={(e) => setBranch(e.target.value)} required />
          </label>
          <label>
            Notes
            <input value={description} onChange={(e) => setDescription(e.target.value)} />
          </label>
          <label>
            Status
            <select value={status} onChange={(e) => setStatus(e.target.value)}>
              <option value="Connected">Connected</option>
              <option value="Paused">Paused</option>
            </select>
          </label>
          <div className="row">
            <button type="submit" disabled={busy}>Save</button>
            <button type="button" onClick={() => setEditing(false)}>Cancel</button>
          </div>
        </form>
      )}
    </li>
  );
}

export default RepoCard;
