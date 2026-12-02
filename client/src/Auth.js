import { useState } from 'react';
import { api } from './api';

function Auth({ onLogin, notice }) {
  const [isLogin, setIsLogin] = useState(true);
  const [username, setUsername] = useState('');
  const [password, setPassword] = useState('');
  const [message, setMessage] = useState('');
  const [busy, setBusy] = useState(false);
  const [showPw, setShowPw] = useState(false);

  const handleSubmit = async (e) => {
    e.preventDefault();
    setMessage('');
    setBusy(true);
    try {
      const data = await api(isLogin ? '/auth/login' : '/auth/signup', {
        method: 'POST',
        body: { username, password },
        auth: false,
      });
      onLogin(data);
    } catch (err) {
      setMessage(err.message);
    } finally {
      setBusy(false);
    }
  };

  // Add this one extra state next to your others:
// const [showPw, setShowPw] = useState(false);
// And import the stylesheet once: import './auth.css';

return (
  <main className="auth">
    <aside className="auth-aside" aria-hidden="true">
      <div className="auth-brand">
        <span className="brand-logo">R</span>
        <span className="brand-name">rino<span className="brand-dot">.</span></span>
      </div>

      <div className="auth-aside-body">
        <h2>Every project, one branch away.</h2>
        <p>Keep your repos, tasks and notes in a single workspace.</p>
      </div>

      <svg className="branch-art" viewBox="0 0 320 360" fill="none">
        <path className="b-line" d="M40 0 V360" />
        <path className="b-line b-delay1" d="M40 90 C40 130 140 110 140 160 V250 C140 290 40 270 40 310" />
        <path className="b-line b-delay2" d="M40 150 C40 180 240 170 240 220 V270" />
        <circle className="b-node" cx="40" cy="90" r="6" />
        <circle className="b-node b-node-hot" cx="140" cy="205" r="7" />
        <circle className="b-node" cx="40" cy="150" r="6" />
        <circle className="b-node" cx="240" cy="270" r="6" />
        <circle className="b-node" cx="40" cy="310" r="6" />
      </svg>
    </aside>

    <section className="auth-main">
      <div className="auth-card">
        <div className="auth-brand auth-brand-mobile">
          <span className="brand-logo">R</span>
          <span className="brand-name">rino<span className="brand-dot">.</span></span>
        </div>

        <header className="auth-header">
          <h1>{isLogin ? 'Welcome back' : 'Create your account'}</h1>
          <p>
            {isLogin
              ? 'Sign in to pick up where you left off.'
              : 'Set up your workspace in under a minute.'}
          </p>
        </header>

        {notice && <div className="msg msg-warn" role="status">{notice}</div>}

        <form onSubmit={handleSubmit} className="stack">
          <div className="auth-field">
            <label htmlFor="username">Username</label>
            <input
              id="username"
              type="text"
              placeholder="e.g. ada_dev"
              onChange={(e) => setUsername(e.target.value)}
              autoComplete="off"
              required
            />
          </div>

          <div className="auth-field">
            <label htmlFor="password">Password</label>
            <div className="pw-wrap">
              <input
                id="password"
                type={showPw ? 'text' : 'password'}
                placeholder={isLogin ? 'Your password' : 'At least 8 characters'}
                onChange={(e) => setPassword(e.target.value)}
                autoComplete={isLogin ? 'current-password' : 'new-password'}
                required
                minLength={isLogin ? undefined : 8}
              />
              <button
                type="button"
                className="pw-toggle"
                onClick={() => setShowPw(!showPw)}
                aria-label={showPw ? 'Hide password' : 'Show password'}
              >
                {showPw ? 'Hide' : 'Show'}
              </button>
            </div>
            {!isLogin && <small>Use at least 8 characters.</small>}
          </div>

          <button type="submit" disabled={busy} className="auth-submit">
            {busy ? 'Please wait…' : isLogin ? 'Sign in' : 'Create account'}
          </button>
        </form>

        {message && <div className="msg msg-err" role="alert">{message}</div>}

        <p className="auth-footer">
          {isLogin ? 'New to Rino?' : 'Already have an account?'}
          <button
            type="button"
            className="link"
            onClick={() => {
              setIsLogin(!isLogin);
              setMessage('');
            }}
          >
            {isLogin ? 'Create an account' : 'Sign in'}
          </button>
        </p>
      </div>
    </section>
  </main>
);
}

export default Auth;
