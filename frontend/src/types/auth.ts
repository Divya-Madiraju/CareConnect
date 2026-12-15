export type UserRole =
  | "patient"
  | "doctor"
  | "nurse"
  | "emergency_clinician"
  | "pharmacist"
  | "lab_tech"
  | "radiologist"
  | "receptionist"
  | "billing_staff"
  | "insurance_admin"
  | "hospital_admin"
  | "super_admin";

export interface UserProfile {
  id: string;
  organization_id: string;
  email: string;
  full_name: string;
  role: UserRole;
  is_active: boolean;
  mfa_enabled: boolean;
  permissions: string[];
}

export interface TokenPair {
  access_token: string;
  refresh_token: string;
  token_type: string;
  expires_in_seconds: number;
  user_id: string;
  organization_id: string;
  role: UserRole;
}
