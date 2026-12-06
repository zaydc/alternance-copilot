import { NavLink, Navigate, Route, Routes } from 'react-router'
import './App.css'
import PageAEnvoyer from './PageAEnvoyer'
import PageEntreprises from './PageEntreprises'
import PageFiche from './PageFiche'
import PageOffres from './PageOffres'
import PageProfil from './PageProfil'
import PageSuivi from './PageSuivi'

export default function App() {
  return (
    <>
      <nav className="navigation">
        <NavLink to="/a-envoyer">À envoyer</NavLink>
        <NavLink to="/entreprises">Entreprises</NavLink>
        <NavLink to="/offres">Offres</NavLink>
        <NavLink to="/suivi">Suivi</NavLink>
        <NavLink to="/profil">Profil</NavLink>
      </nav>
      <Routes>
        <Route path="/" element={<Navigate to="/a-envoyer" replace />} />
        <Route path="/a-envoyer" element={<PageAEnvoyer />} />
        <Route path="/entreprises" element={<PageEntreprises />} />
        <Route path="/entreprises/:entrepriseId" element={<PageFiche />} />
        <Route path="/offres" element={<PageOffres />} />
        <Route path="/suivi" element={<PageSuivi />} />
        <Route path="/profil" element={<PageProfil />} />
      </Routes>
    </>
  )
}
