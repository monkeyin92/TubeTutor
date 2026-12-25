import { useEffect, useState } from 'react';
import { BrowserRouter, Navigate, Route, Routes } from 'react-router-dom';
import { CoursePage } from './pages/CoursePage';
import { HomePage } from './pages/HomePage';
import { PlaylistDetailPage } from './pages/PlaylistDetailPage';
import { SettingsPage } from './pages/SettingsPage';

export function App() {
  const [dark, setDark] = useState<boolean>(() => {
    try {
      return localStorage.getItem('tubetutor-theme') === 'dark';
    } catch {
      return false;
    }
  });

  useEffect(() => {
    const root = document.documentElement;
    if (dark) root.classList.add('dark');
    else root.classList.remove('dark');
    try {
      localStorage.setItem('tubetutor-theme', dark ? 'dark' : 'light');
    } catch {
      // ignore storage errors
    }
  }, [dark]);

  const toggle = () => setDark((d) => !d);

  return (
    <BrowserRouter>
      <Routes>
        <Route path="/" element={<HomePage dark={dark} onToggleTheme={toggle} />} />
        <Route path="/playlists" element={<Navigate to="/" replace />} />
        <Route
          path="/playlists/:playlistId"
          element={<PlaylistDetailPage dark={dark} onToggleTheme={toggle} />}
        />
        <Route path="/settings" element={<SettingsPage dark={dark} onToggleTheme={toggle} />} />
        <Route path="/course/:id" element={<CoursePage dark={dark} onToggleTheme={toggle} />} />
      </Routes>
    </BrowserRouter>
  );
}

export default App;
