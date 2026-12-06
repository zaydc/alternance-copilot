import { NavLink, Navigate, Route, Routes } from 'react-router'
import './App.css'
import PageAEnvoyer from './PageAEnvoyer'
import PageOffres from './PageOffres'
import PageSuivi from './PageSuivi'

export default function App() {
  return (
    <>
      <nav className="navigation">
        <NavLink to="/a-envoyer">À envoyer</NavLink>
        <NavLink to="/offres">Offres</NavLink>
        <NavLink to="/suivi">Suivi</NavLink>
      </nav>
      <Routes>
        <Route path="/" element={<Navigate to="/a-envoyer" replace />} />
        <Route path="/a-envoyer" element={<PageAEnvoyer />} />
        <Route path="/offres" element={<PageOffres />} />
        <Route path="/suivi" element={<PageSuivi />} />
      </Routes>
    </>
  )
}
