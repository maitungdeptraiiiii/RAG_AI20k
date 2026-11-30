import { useEffect, useState } from 'react';
import { createRoot } from 'react-dom/client';
import App from './App.tsx';
import DossierStudio from './DossierStudio.tsx';
import ChangeDesk from './ChangeDesk.tsx';
import './index.css';

// #ho-so: soát hồ sơ nhiều văn bản; #w05: thay đổi luật (duyệt, giám sát); còn lại: soát một hợp đồng.
function Root() {
  const [hash, setHash] = useState(window.location.hash);
  useEffect(() => {
    const on = () => setHash(window.location.hash);
    window.addEventListener('hashchange', on);
    return () => window.removeEventListener('hashchange', on);
  }, []);
  const exit = () => { window.location.hash = ''; };
  if (hash === '#w05') return <ChangeDesk onExit={exit} />;
  return hash === '#ho-so' ? <DossierStudio onExit={exit} /> : <App />;
}

createRoot(document.getElementById('root')!).render(<Root />);
