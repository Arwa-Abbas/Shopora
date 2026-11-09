import { SystemStatus } from "@/components/system-status";

export default function SettingsPage() {
  return <div className="settings-page"><span className="section-overline">WORKSPACE PREFERENCES</span><h2>Make Shopora yours.</h2><p className="settings-intro">Manage your appearance, workspace identity, and service connection.</p><section className="settings-card"><span className="card-kicker">DISPLAY</span><h3>Appearance</h3><p>Switch between light and dark mode from the top bar. Shopora remembers your choice on this device.</p></section><section className="settings-card"><span className="card-kicker">PROFILE</span><h3>Guest workspace</h3><p>You’re currently browsing locally as a guest. Account profiles and cloud-synced conversations will arrive in a later phase.</p></section><section className="settings-card"><span className="card-kicker">SERVICE</span><h3>API connection</h3><SystemStatus /></section></div>;
}
