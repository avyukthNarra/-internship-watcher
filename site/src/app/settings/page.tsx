import { createClient } from "@/lib/supabase/server";
import { SettingsPage } from "@/components/settings/settings-page";
import "@/styles/settings.css";

export default async function Settings() {
  const supabase = await createClient();
  const {
    data: { user },
  } = await supabase.auth.getUser();
  if (!user) return null;
  return <SettingsPage userId={user.id} email={user.email ?? ""} />;
}
