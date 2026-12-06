import { NavLink, Navigate, Route, Routes } from 'react-router'
import './App.css'
import PageOffres from './PageOffres'
import PageSuivi from './PageSuivi'

export default function App() {
  return (
    <>
      <nav className="navigation">
        <NavLink to="/offres">Offres</NavLink>
        <NavLink to="/suivi">Suivi</NavLink>
      </nav>
      <Routes>
        <Route path="/" element={<Navigate to="/offres" replace />} />
        <Route path="/offres" element={<PageOffres />} />
        <Route path="/suivi" element={<PageSuivi />} />
      </Routes>
    </>
  )
}
