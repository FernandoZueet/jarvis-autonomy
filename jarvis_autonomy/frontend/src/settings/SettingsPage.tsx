import { useEffect, useState } from "react";
import { api, errorMessage } from "../api";
import "./settings.css";

type Entity = {entity_id: string; name: string};
type Settings = {configured: boolean; revision: number; conversation_agent: string | null; ai_task_entity: string | null; block_sensor: string | null; allowed_targets: string[]};
type Policy = {mcp_allow_prompts: boolean; daily_ai_limit: number; bridge_configured: boolean; task_configured: boolean; mcp_configured: boolean};
type Catalog = {connected: boolean; entities: Entity[]};
function EntitySelect({label, detail, value, options, onChange}: {label:string;detail:string;value:string|null;options:Entity[];onChange:(id:string|null)=>void}) {
  return <label className="field">{label}<select value={value ?? ""} onChange={e=>onChange(e.target.value || null)}>
    <option value="">Not selected</option>
    {value && !options.some(e=>e.entity_id===value) && <option value={value}>{value} (not available)</option>}
    {options.map(e=><option key={e.entity_id} value={e.entity_id}>{e.name} · {e.entity_id}</option>)}
  </select><small>{detail}</small></label>;
}
export function SettingsPage() {
  const [data,setData]=useState<Settings|null>(null),[policy,setPolicy]=useState<Policy|null>(null),[catalog,setCatalog]=useState<Catalog>({connected:false,entities:[]});
  const [saved,setSaved]=useState<Settings|null>(null),[savedPolicy,setSavedPolicy]=useState<Policy|null>(null);
  const [busy,setBusy]=useState(false),[error,setError]=useState(""),[notice,setNotice]=useState("");
  async function load() {
    setBusy(true);setError("");setNotice("");
    try {
      const [s,p,c]=await Promise.all([api<Settings>("settings"),api<Policy>("settings/policy"),api<Catalog>("settings/entities")]);
      setData(s);setSaved(s);setPolicy(p);setSavedPolicy(p);setCatalog(c);
    } catch(e){setError(errorMessage(e));} finally{setBusy(false);}
  }
  useEffect(()=>{void load();},[]);
  const changed=JSON.stringify(data)!==JSON.stringify(saved), policyChanged=JSON.stringify(policy)!==JSON.stringify(savedPolicy);
  async function saveSettings() {
    if(!data)return;
    setBusy(true);setError("");setNotice("");
    try {
      const {configured:_,...fields}=data;
      const {revision,conversation_agent,ai_task_entity}=fields;
      const next=await api<Settings>("settings",{method:"PATCH",body:JSON.stringify({revision,conversation_agent,ai_task_entity})});
      setSaved(next);setData(next);window.dispatchEvent(new Event("jarvis-settings-saved"));setNotice("Settings saved. Home Assistant will synchronize automatically.");
    }catch(e){setError(errorMessage(e));}finally{setBusy(false);}
  }
  async function savePolicy() {
    if(!policy)return;
    setBusy(true);setError("");setNotice("");
    try{
      const next=await api<Policy>("settings/policy",{method:"PUT",body:JSON.stringify({mcp_allow_prompts:policy.mcp_allow_prompts,daily_ai_limit:policy.daily_ai_limit})});
      setPolicy(next);setSavedPolicy(next);setNotice("Execution policy saved.");
    }catch(e){setError(errorMessage(e));}finally{setBusy(false);}
  }
  const domain=(prefix:string)=>catalog.entities.filter(e=>e.entity_id.startsWith(prefix+"."));
  return <>
    <div className="page-heading"><div><h1>Settings</h1><p className="muted">Choose how Jarvis uses your Home Assistant.</p></div><button disabled={busy} onClick={()=>{if(!changed&&!policyChanged||window.confirm("Discard unsaved changes?"))void load();}}>Refresh</button></div>
    {error&&<p className="error-banner" role="alert">{error}</p>}{notice&&<p className="notice" role="status">{notice}</p>}
    <section className="panel settings-connection"><div><h2>Home Assistant connection</h2><p className="muted">{catalog.connected?"Entity catalog received from your integration.":"Waiting for the companion integration. Reload the integration or refresh this page."}</p></div><span className={catalog.connected?"settings-dot online":"settings-dot"}>{catalog.connected?"Connected":"Waiting"}</span></section>
    {data&&<section className="panel settings-section"><div className="section-head"><div><h2>AI destinations</h2><p className="muted">The default selections also appear as native Home Assistant select entities.</p></div></div>
      <fieldset disabled={busy||!catalog.connected||!data.configured}>
        <div className="form-grid">
          <EntitySelect label="Default conversation agent" detail="Processes scheduled instructions when no specific destination is selected." value={data.conversation_agent} options={domain("conversation")} onChange={v=>setData({...data,conversation_agent:v})}/>
          <EntitySelect label="Default AI Task" detail="Used by Improve with AI in the Tasks and Prompts editors." value={data.ai_task_entity} options={domain("ai_task")} onChange={v=>setData({...data,ai_task_entity:v})}/>
        </div>
        <div className="actions"><button disabled={!changed} onClick={()=>setData(saved)}>Discard</button><button className="primary" disabled={!changed} onClick={()=>void saveSettings()}>Save destinations</button></div>
      </fieldset></section>}
    {policy&&<section className="panel settings-section"><h2>Autonomy & safety</h2><fieldset disabled={busy}>
      <div className="setting-item"><div><strong>Jinja rendering</strong><p className="muted">Available for administrator-authored task text and saved prompts.</p></div><span className="settings-dot online">Always on</span></div>
      <label className="setting-item"><div><strong>Allow MCP prompt execution</strong><p className="muted">Allows the AI to render explicitly shared prompts and dispatch scheduled instructions. Individual tool switches still apply.</p></div><input type="checkbox" className="setting-checkbox" checked={policy.mcp_allow_prompts} onChange={e=>setPolicy({...policy,mcp_allow_prompts:e.target.checked})}/></label>
      <label className="field">Scheduled AI runs per rolling 24 hours<input type="number" min={0} max={1000} step={1} value={policy.daily_ai_limit} onChange={e=>setPolicy({...policy,daily_ai_limit:e.target.valueAsNumber})}/><small>0 pauses scheduled AI dispatch. Manual editor improvements, feed collection and prompt previews are independent.</small></label>
      <div className="actions"><button disabled={!policyChanged} onClick={()=>setPolicy(savedPolicy)}>Discard</button><button className="primary" disabled={!policyChanged||!Number.isInteger(policy.daily_ai_limit)||policy.daily_ai_limit<0||policy.daily_ai_limit>1000} onClick={()=>void savePolicy()}>Save policy</button></div>
    </fieldset></section>}
  </>;
}
