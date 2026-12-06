// La lettre et le CV adapté que Claude a rédigés pour une cible : une entreprise (sa fiche) ou une offre (son
// détail). Le composant ne sait pas laquelle : il reçoit l'adresse du PDF et les textes qui changent
import type { components } from './schema-api'

type LettreRedigee = components['schemas']['LettreRedigee']
type CvAdapte = components['schemas']['CvAdapte']

function date(iso: string) {
  return new Date(iso).toLocaleDateString('fr-FR')
}

export function Lettre({
  pdf,
  lettre,
  presentation,
  occupe,
  onRediger,
}: {
  pdf: string
  lettre: LettreRedigee | null
  // Ce que fait l'outil, tant qu'aucune lettre n'est rédigée
  presentation: string
  occupe: boolean
  onRediger: () => void
}) {
  return (
    <>
      {lettre ? (
        <>
          <p className="meta">
            <span>Rédigée le {date(lettre.date)}</span>
            {lettre.versions > 1 && <span>{lettre.versions} versions</span>}
          </p>
          <div className="brouillon">
            <p className="brouillon-objet">Objet : {lettre.objet}</p>
            {lettre.paragraphes.map((paragraphe) => (
              <p key={paragraphe} className="brouillon-corps">
                {paragraphe}
              </p>
            ))}
          </div>
          <Pdf url={pdf} present={lettre.pdf} nom="la lettre" />
        </>
      ) : (
        <p>{presentation}</p>
      )}
      <div className="actions">
        <button
          type="button"
          className="bouton bouton-principal"
          disabled={occupe}
          onClick={onRediger}
        >
          {lettre ? 'Regénérer la lettre' : 'Rédiger la lettre de motivation'}
        </button>
        <span className="meta">20 à 40 s, sur le quota de Claude</span>
      </div>
    </>
  )
}

export function Cv({
  pdf,
  cv,
  presentation,
  bouton,
  occupe,
  onAdapter,
}: {
  pdf: string
  cv: CvAdapte | null
  presentation: string
  // Le bouton tant qu'aucun CV n'est adapté : « Adapter mon CV à cette offre »
  bouton: string
  occupe: boolean
  onAdapter: () => void
}) {
  return (
    <>
      {cv ? (
        <>
          <p className="meta">
            <span>Adapté le {date(cv.date)}</span>
            {cv.versions > 1 && <span>{cv.versions} versions</span>}
          </p>
          {cv.alertes.map((alerte) => (
            <p key={alerte} className="alerte">
              {alerte}
            </p>
          ))}
          {cv.conseil && <p className="justification">Conseil : {cv.conseil}</p>}
          <Pdf url={pdf} present={cv.pdf} nom="le CV" />
          <h3>Ce qui a changé</h3>
          {cv.changements.length === 0 && <p className="meta">Aucun texte modifié.</p>}
          <ul className="changements">
            {cv.changements.map((changement) => (
              <li key={changement.section + changement.avant}>
                <p className="meta">{changement.section}</p>
                {/* <del> et <ins> : un texte retiré et un texte ajouté, au sens du HTML */}
                <del>{changement.avant}</del>
                <ins>{changement.apres}</ins>
                <p className="meta">{changement.pourquoi}</p>
              </li>
            ))}
          </ul>
        </>
      ) : (
        <p>{presentation}</p>
      )}
      <div className="actions">
        <button
          type="button"
          className="bouton bouton-principal"
          disabled={occupe}
          onClick={onAdapter}
        >
          {cv ? 'Regénérer le CV' : bouton}
        </button>
        <span className="meta">Environ 1 min, sur le quota de Claude</span>
      </div>
    </>
  )
}

// Le PDF servi par l'API, ou la raison de son absence (fichier supprimé de data/ depuis)
function Pdf({ url, present, nom }: { url: string; present: boolean; nom: string }) {
  return present ? (
    <div className="pieces">
      <a className="bouton" href={url} download>
        Télécharger le PDF
      </a>
    </div>
  ) : (
    <p className="alerte">Le fichier PDF a été supprimé : regénère {nom}.</p>
  )
}
