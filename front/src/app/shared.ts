/** Recolle les lignes coupées par l'extraction PDF (un mot par ligne), en gardant puces et paragraphes. */
export function tidy(text: string | null | undefined): string {
  if (!text) return '';
  return text
    .replace(/\r/g, '')
    .replace(/\n{2,}/g, '\u0000')
    .replace(/\n(?=\s*(•|-\s|\d+[.)]\s))/g, '\u0001')
    .replace(/\s*\n\s*/g, ' ')
    .replace(/\u0001/g, '\n')
    .replace(/\u0000/g, '\n\n')
    .trim();
}

/** Libellé lisible de la source, sans arborescence : nom du book PDF ou domaine du site. */
export function sourceLabel(s: { source_file?: string; source_url?: string; source?: string }): string {
  if (s.source?.startsWith('web') && s.source_url) {
    try {
      return new URL(s.source_url).hostname.replace(/^www\./, '');
    } catch {
      /* URL invalide : repli sur le nom de fichier */
    }
  }
  const file = (s.source_file ?? '').split(/[\/]/).pop() ?? '';
  return file.replace(/\.pdf$/i, '') || '—';
}

/** Date d'ajout d'un sujet (ISO complet ou AAAA-MM-JJ) au format jj/mm/aaaa. */
export function addedOn(iso?: string | null): string {
  if (!iso) return '—';
  const m = /^(\d{4})-(\d{2})-(\d{2})$/.exec(iso);
  return m ? `${m[3]}/${m[2]}/${m[1]}` : new Date(iso).toLocaleDateString('fr-FR');
}
