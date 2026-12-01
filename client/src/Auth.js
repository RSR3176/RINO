import { useState } from 'react';
import { api } from './api';

function Auth({ onLogin, notice }) {
  const [isLogin, setIsLogin] = useState(true);
  const [username, setUsername] = useState('');
  const [password, setPassword] = useState('');
  const [message, setMessage] = useState('');
  const [busy, setBusy] = useState(false);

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

  return (
    <div className="auth">
      <h3>{isLogin ? 'Login' : 'Sign Up'}</h3>
      {notice && <p className="msg msg-warn">{notice}</p>}
      <form onSubmit={handleSubmit} className="stack">
        <input
          type="text"
          placeholder="Username"
          value={username}
          onChange={(e) => setUsername(e.target.value)}
          autoComplete="username"
          required
        />
        <input
          type="password"
          placeholder={isLogin ? 'Password' : 'Password (min 8 characters)'}
          value={password}
          onChange={(e) => setPassword(e.target.value)}
          autoComplete={isLogin ? 'current-password' : 'new-password'}
          required
        />
        <button type="submit" disabled={busy}>
          {busy ? 'Please wait...' : isLogin ? 'Login' : 'Sign Up'}
        </button>
      </form>

      {message && <p className="msg msg-err">{message}</p>}

      <button
        type="button"
        className="link"
        onClick={() => {
          setIsLogin(!isLogin);
          setMessage('');
        }}
      >
        {isLogin ? 'Need an account? Sign Up' : 'Already have an account? Login'}
      </button>
    </div>
  );
}

export default Auth;
