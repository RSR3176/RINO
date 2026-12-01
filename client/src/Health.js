<<<<<<< HEAD
import { useEffect, useState } from "react";

export default function App() {
  const [status, setStatus] = useState("Checking backend...");

  useEffect(() => {
    fetch("http://localhost:8000/health")
      .then((res) => res.json())
      .then((data) => setStatus(data.status))
      .catch(() => setStatus("Backend offline"));
  }, []);

  return (
    <div>
      <h1>Backend Status: {status}</h1>
    </div>
  );
}
=======
import { useState, useEffect } from 'react';
import { API_URL } from './api';

function HealthStatus({ intervalMs = 3000 }) {
  const [status, setStatus] = useState('Checking...');
  const [lastUpdated, setLastUpdated] = useState(null);

  useEffect(() => {
    const checkHealth = async () => {
      try {
        const response = await fetch(`${API_URL}/health`);
        if (!response.ok) throw new Error('Server error');

        const data = await response.json(); // Expects {"status": "Healthy"}
        setStatus(data.status);
      } catch {
        setStatus('Unreachable');
      } finally {
        setLastUpdated(new Date().toLocaleTimeString());
      }
    };

    checkHealth();
    const timer = setInterval(checkHealth, intervalMs);

    return () => clearInterval(timer);
  }, [intervalMs]);

  const isHealthy = status === 'Healthy';

  return (
    <div className="health">
      <span className={`dot ${isHealthy ? 'dot-ok' : 'dot-bad'}`} />
      <span>
        API Status: <strong>{status}</strong>
      </span>
      {lastUpdated && <small className="muted">(Updated: {lastUpdated})</small>}
    </div>
  );
}

export default HealthStatus;
>>>>>>> eb22de7 (Add token auth, GitHub connect, repo CRUD, readiness checks, homepage UI)
