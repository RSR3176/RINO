import { render, screen } from '@testing-library/react';
import App from './App';

<<<<<<< HEAD
test('renders learn react link', () => {
  render(<App />);
  const linkElement = screen.getByText(/learn react/i);
  expect(linkElement).toBeInTheDocument();
=======
beforeEach(() => {
  localStorage.clear();
  global.fetch = jest.fn(() =>
    Promise.resolve({ ok: true, status: 200, json: () => Promise.resolve({ status: 'Healthy' }) })
  );
});

// Health polling updates state after mount; wait for it so tests finish cleanly.
const settle = () => screen.findByText('Healthy');

test('shows the login form when there is no session', async () => {
  render(<App />);
  await settle();
  expect(screen.getByRole('heading', { name: /login/i })).toBeInTheDocument();
  expect(screen.getByPlaceholderText(/username/i)).toBeInTheDocument();
});

test('an expired stored session is ignored', async () => {
  localStorage.setItem(
    'rino_session',
    JSON.stringify({ access_token: 'x', username: 'old', expires_at: '2000-01-01T00:00:00Z' })
  );
  render(<App />);
  await settle();
  expect(screen.getByRole('heading', { name: /login/i })).toBeInTheDocument();
>>>>>>> eb22de7 (Add token auth, GitHub connect, repo CRUD, readiness checks, homepage UI)
});
