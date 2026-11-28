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
