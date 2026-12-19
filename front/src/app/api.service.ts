import { HttpClient, HttpParams } from '@angular/common/http';
import { Injectable, inject } from '@angular/core';
import { Observable } from 'rxjs';

/** Toutes les requêtes passent par /api (proxy de dev vers FastAPI, cf. proxy.conf.json). */
const API = '/api';

export type Method = 'hybrid' | 'embedding' | 'tfidf' | 'exact';

export interface SubjectLight {
  id: string;
  company: string;
  title: string;
  campaign: string;
  published?: string;
  domain: string;
  location: string;
  duration: string;
  skills: string[];
  source: string;
  source_url: string;
  source_file: string;
  page: number | null;
  extraction_method: string;
  apply_contact: string;
  extra_skills?: string[];
  first_seen?: string;
  apply_mode?: 'formulaire' | 'site' | 'email' | 'offre';
  cover_letter?: boolean;
}

export interface Subject extends SubjectLight {
  description: string;
  tasks: string;
  requirements: string;
  profile: string;
  specialties: string[];
  nb_interns: number | null;
  department: string;
}

export interface Explanation {
  matched_skills: string[];
  missing_skills: string[];
  related_skills: Record<string, string[]>;
  demonstrated_skills: string[];
  matched_extra?: string[];
  subject_extra?: string[];
  coverage: number | null;
  cv_evidence: { passage: string; similarity: number } | null;
  summary: string;
}

export interface Recommendation {
  rank: number;
  score: number;
  subject: Subject;
  explanation: Explanation;
  components?: Record<string, number>;
}

export interface CvStructured {
  education: { degree?: string; school?: string; start?: string; end?: string }[];
  experience: { role?: string; company?: string; start?: string; end?: string; duration?: string; description?: string }[];
  projects: { title: string; description: string; skills: string[] }[];
}

export interface NotificationItem {
  subject_id: string;
  rank: number;
  score: number;
  title: string;
  company: string;
  location: string;
  contact: string;
  source_url: string;
  first_seen?: string;
  matched_skills?: string[];   // absents des notifications de l'ancien format
  missing_skills?: string[];
  active?: boolean;            // faux : l'offre n'est plus dans la dernière collecte
  why: string;
}

export interface NotificationBatch { profile: string; campaign: string; items: NotificationItem[]; }

export interface NotificationsResponse {
  email_configured: boolean;
  email_to: string;
  profiles: string[];
  items: { id: string; ts: string; batches: NotificationBatch[] }[];
}

export interface RecommendResponse {
  cv: { name: string; skills: string[]; demonstrated: string[]; sections: string[]; structured: CvStructured; extra?: string[] };
  method: Method;
  campaign: string;
  n_subjects: number;
  results: Recommendation[];
}

export interface Counted { name: string; count: number; }

export interface Meta {
  total: number;
  campaigns: string[];
  companies: Counted[];
  skills: Counted[];
  sources: Counted[];
  by_campaign: Record<string, number>;
}

export interface Page<T> { total: number; items: T[]; }

export interface SourceInfo {
  name: string;
  label?: string;
  type: string;
  nature: 'statique' | 'periodique';
  enabled: boolean;
  tos_checked: boolean;
  url: string;
  campaign: string;
  verification: string;
  checked: string | null;
  subjects: number;
  last_new: number;
}

export type RunKind = 'collecte' | 'manuel' | 'recalcul';
export interface Run { kind: RunKind; id: number; ts: string; n_total: number; n_new: number; n_updated: number; new_ids: string[]; }

export interface Evaluation {
  available: boolean;
  methods?: Record<string, number | string>[];
  per_cv?: Record<string, number | string>[];
  report?: string;
}

export interface ApplyInfo {
  mode: 'formulaire' | 'site' | 'email' | 'offre';
  url: string;
  email: string;
  emails: string[];
  label: string;
  source_url: string;
  cover_letter: boolean;
  llm_configured: boolean;
  language: 'fr' | 'en';
  provider: string;
}

export interface MailDraft {
  to: string;
  alternatives: string[];
  subject: string;
  body: string;
  provider: 'gemini' | 'ollama';
  model: string;
  mode: string;
  cover_letter: boolean;
  follow_up: boolean;     // relance d'une candidature déjà envoyée
  language: 'fr' | 'en';
  /** Compétences absentes du CV que le mail semble attribuer au candidat, avec la phrase. */
  unsupported: { skill: string; sentence: string }[];
  cv_name: string;        // CV utilisé, à joindre
  cv_profile: boolean;    // CV du profil (data/raw/cvs), sinon fichier déposé
  fallback_reason: string;
}

export type AppStatus = 'a_postuler' | 'envoye' | 'relance' | 'reponse' | 'refus';

/** Suivi d'une candidature (base locale). */
export interface Application {
  subject_id: string;
  status: AppStatus;
  label: string;
  applied_at: string | null;   // AAAA-MM-JJ
  follow_up: string | null;    // relance prévue
  note: string;
  updated_at: string;
  due: boolean;                // relance à faire
  active: boolean;             // sujet toujours dans la dernière collecte
  subject: SubjectLight | null;
}

export interface ApplicationUpdate {
  status: AppStatus;
  applied_at?: string | null;
  follow_up?: string | null;
  note?: string;
  reset_follow_up?: boolean;  // « relance faite » : recalculer la prochaine relance
}

export interface SubjectQuery {
  q?: string;
  company?: string;
  skill?: string;
  campaign?: string;
  source?: string;
  skill_mode?: string;
  added?: string;
  apply?: string;
  cover?: boolean;
  offset?: number;
  limit?: number;
  sort?: string;
}

@Injectable({ providedIn: 'root' })
export class ApiService {
  private http = inject(HttpClient);

  meta(): Observable<Meta> {
    return this.http.get<Meta>(`${API}/meta`);
  }

  subjects(query: SubjectQuery): Observable<Page<SubjectLight>> {
    let params = new HttpParams();
    for (const [k, v] of Object.entries(query)) {
      if (v !== undefined && v !== null && v !== '') params = params.set(k, String(v));
    }
    return this.http.get<Page<SubjectLight>>(`${API}/subjects`, { params });
  }

  subject(id: string): Observable<Subject> {
    return this.http.get<Subject>(`${API}/subjects/${id}`);
  }

  applyInfo(id: string): Observable<ApplyInfo> {
    return this.http.get<ApplyInfo>(`${API}/subjects/${id}/apply`);
  }

  /** Lien de téléchargement du CV du profil, dans la langue demandée. */
  profileCvUrl(language: string): string {
    return `${API}/cv/${language}`;
  }

  /** Brouillon d'e-mail de candidature (LLM). Sans fichier, l'API utilise le CV du profil. */
  generateMail(id: string, file: File | null, provider: '' | 'gemini' | 'ollama' = '', language = '',
               followUp = false): Observable<MailDraft> {
    const form = new FormData();
    form.append('follow_up', String(followUp));
    form.append('language', language);
    if (file) form.append('file', file);
    form.append('provider', provider);
    return this.http.post<MailDraft>(`${API}/subjects/${id}/mail`, form);
  }

  recommend(file: File, method: Method, topK: number, campaign: string): Observable<RecommendResponse> {
    const form = new FormData();
    form.append('file', file);
    form.append('method', method);
    form.append('top_k', String(topK));
    form.append('campaign', campaign);
    return this.http.post<RecommendResponse>(`${API}/recommend`, form);
  }

  sources(): Observable<SourceInfo[]> {
    return this.http.get<SourceInfo[]>(`${API}/sources`);
  }

  notifications(limit = 20): Observable<NotificationsResponse> {
    return this.http.get<NotificationsResponse>(`${API}/notifications`, { params: { limit } });
  }

  newSince(since: string): Observable<SubjectLight[]> {
    return this.http.get<SubjectLight[]>(`${API}/new`, { params: { since } });
  }

  runs(): Observable<Run[]> {
    return this.http.get<Run[]>(`${API}/runs?limit=100`);
  }

  ingest(): Observable<Record<string, unknown>> {
    return this.http.post<Record<string, unknown>>(`${API}/ingest`, {});
  }

  evaluation(): Observable<Evaluation> {
    return this.http.get<Evaluation>(`${API}/evaluation`);
  }

  applications(): Observable<Application[]> {
    return this.http.get<Application[]>(`${API}/applications`);
  }

  saveApplication(id: string, body: ApplicationUpdate): Observable<Application> {
    return this.http.put<Application>(`${API}/applications/${id}`, body);
  }

  deleteApplication(id: string): Observable<void> {
    return this.http.delete<void>(`${API}/applications/${id}`);
  }
}
