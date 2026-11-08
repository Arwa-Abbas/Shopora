import { SystemStatus } from "@/components/system-status";

export default function SettingsPage() {
  return <div className="settings-page"><span className="section-overline">WORKSPACE</span><h2>Settings</h2><p className="settings-intro">Manage your local Shopora workspace as the project grows.</p><section className="settings-card"><h3>Appearance</h3><p>Use the light and dark mode switch in the top bar. Your choice is saved in this browser.</p></section><section className="settings-card"><h3>Account</h3><p>You are browsing as a guest. Account sign-in and saved conversations will be added with the persistent user workflow.</p></section><section className="settings-card"><h3>API connection</h3><SystemStatus /></section></div>;
}
