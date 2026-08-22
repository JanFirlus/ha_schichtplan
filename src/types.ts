export interface HomeAssistant {
  states: Record<string, { attributes: Record<string, unknown>; last_updated: string }>;
  language?: string;
  callApi<T>(method: string, path: string): Promise<T>;
}

export interface ClickAction {
  action: "more-info" | "navigate" | "none" | "call-service";
  navigation_path?: string;
}

export interface ShiftCalendarCardConfig {
  type: string;
  title?: string;
  persons: string[];
  days?: number;
  start_of_week?: "monday" | "sunday";
  show_weekends?: boolean;
  show_location?: boolean;
  show_time?: boolean;
  show_shift_type?: boolean;
  show_description?: boolean;
  show_free_days?: boolean;
  show_empty_days?: boolean;
  compact?: boolean;
  hide_past_days?: boolean;
  highlight_vacation?: boolean;
  click_action?: ClickAction;
}

export interface PersonInfo {
  person_id: string;
  person_name: string;
  color: string | null;
  icon: string | null;
  active: boolean;
  entity_id: string;
}

export interface ShiftEventDto {
  person_id: string;
  person_name: string;
  uid: string;
  original_uid: string;
  recurrence_id: string | null;
  summary: string;
  description: string | null;
  location: string | null;
  start: string;
  end: string;
  all_day: boolean;
  shift_id: string | null;
  shift_name: string | null;
  shift_category: string | null;
  color: string | null;
  icon: string | null;
}
