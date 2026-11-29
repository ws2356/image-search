// Wire types — mirrors dt_image_search/index_server/serializers.py contract.
// Every id is a string on the wire.
export interface FolderDto {
  id: string
  path: string
  status: number
  added_at: string
  updated_at?: string | null
}

export interface FileDto {
  id: string
  path: string
  folder_id: string
  status: number
}

export interface SearchResultDto {
  id: string
  path: string
  folder_id: string
  score: number
}

export interface FoldersResponse {
  folders: FolderDto[]
}

export interface SearchResponse {
  results: SearchResultDto[]
}

export interface BrowseResponse {
  folder: FolderDto
  // Navigation directories share the registered root's id; key them by path.
  subfolders: FolderDto[]
  files: FileDto[]
}

export interface ModelDownloadStatus {
  state: 'downloading' | 'completed' | 'failed'
  downloaded_bytes: number
  total_bytes: number | null
}

export interface StatusResponse {
  model_state: string
  model_download?: ModelDownloadStatus | null
  folders: FolderDto[]
}

export interface MobileBackupFolder {
  folder_id: string
  folder_path: string
  device_name: string
  platform: string
  transfer_state: string
  session_id: string | null
  status: string | null
  total_assets: number
  transferred_count: number
  failed_count: number
  updated_at: string | null
  last_backup_at: string | null
}

export type MobileBackupDecision = 'continue_in_selected_folder' | 'backup_in_new_folder' | 'cancel'

export interface MobilePairing {
  session_id: string
  destination_parent: string
  state: 'waiting' | 'accepted' | 'pairing_mismatched' | 'pairing_stopped' | 'rejected' | 'expired'
  message: string
  device_name: string | null
  folder_path: string | null
  transport: string | null
  qr_image: string | null
  expires_at: string
  seconds_remaining: number
  mismatch: { selected_folder_path: string; replacement_device_name: string } | null
}

export interface MobileBackupStatus {
  destination_parent: string
  folders: MobileBackupFolder[]
  pairing: MobilePairing | null
}

export interface MobileUsbSupport {
  is_windows: boolean
  is_ready: boolean
  can_install: boolean
  missing_components: string[]
}
