export type Session = {
  access_token: string
  role: 'admin' | 'setter' | 'centre' | 'trustee'
  name: string
  mfa_setup_required: boolean
  centre_status?: 'pending' | 'approved' | 'rejected' | null
}

export type Paper = {
  id: string
  batch_id?: string | null
  candidate_number?: number | null
  centre_id: string
  version: number
  status: string
  release_at: string
  exam_start_at?: string | null
  approvals: number
  rejections: number
  recipient_count?: number
  sha256?: string
}

export type DashboardCard = {
  label: string
  value: string | number
  note: string
}

export type DashboardSummary = {
  cards: DashboardCard[]
}

export type Centre = {
  id: string
  centre_name: string
  registration_id: string
  email: string
  status: string
}

export type Question = {
  id: string
  setter_name?: string
  topic: string
  difficulty: number
  body: string
  options: string[]
  status: string
  created_at: string
}
