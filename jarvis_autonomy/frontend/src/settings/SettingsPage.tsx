import { useEffect, useState } from "react";
import { api, errorMessage } from "../api";
import "./settings.css";

type Entity = {entity_id: string; name: string};
type Settings = {configured: boolean; revision: number; conversation_agent: string | null; ai_task_entity: string | null; block_sensor: string | null; allowed_targets: string[]; allowed_event_entities: string[]};
type Policy = {mcp_allow_prompts: boolean; daily_ai_limit: number; bridge_configured: boolean; task_configured: boolean; mcp_configured: boolean};
type Catalog = {connected: boolean; entities: Entity[]};
function EntitySelect({label, detail, value, options, onChange}: {label:string;detail:string;value:string|null;options:Entity[];onChange:(id:string|null)=>void}) {
  return <label className="field">{label}<select value={value ?? ""} onChange={e=>onChange(e.target.value || null)}>
    <option value="">Not selected</option>
    {value && !options.some(e=>e.entity_id===value) && <option value={value}>{value} (not available)</option>}
    {options.map(e=><option key={e.entity_id} value={e.entity_id}>{e.name} · {e.entity_id}</option>)}
  </select><small>{detail}</small></label>;
}
function EntityPicker({label, selected, options, onChange}: {label:string;selected:string[];options:Entity[];onChange:(ids:string[])=>void}) {
  const [query,setQuery]=useState("");
  const [show,setShow]=useState(false);
  const filtered=options.filter(e=>!selected.includes(e.entity_id) && (e.name+" "+e.entity_id).toLowerCase().includes(query.toLowerCase())).slice(0,30);
  return <div className="entity-picker"><div className="setting-picker-heading"><strong>{label}</strong><small>{selected.length}/100</small></div>
    <div className="entity-chips">{selected.map(id=><button type="button" key={id} onClick={()=>onChange(selected.filter(e=>e!==id))} aria-label={"Remove "+id}>{options.find(e=>e.entity_id===id)?.name ?? id}<span aria-hidden="true"> ×</span></button>)}{!selected.length&&<small>None selected</small>}</div>
    <input aria-label={"Search "+label} value={query} onFocus={()=>setShow(true)} onChange={e=>{setShow(true);setQuery(e.target.value);}} placeholder="Search by name or entity ID"/>
    {show&&<div className="entity-results"><div className="setting-picker-heading"><small>Choose an entity</small><button type="button" onClick={()=>setShow(false)}>Close</button></div>{filtered.map(e=><button type="button" disabled={selected.length>=100} className="entity-result" key={e.entity_id} onClick={()=>{onChange([...selected,e.entity_id]);setQuery("");}}><strong>{e.name}</strong><small>{e.entity_id}</small><span aria-hidden="true">+</span></button>)}{!filtered.length&&<p className="muted">No matching entities.</p>}</div>}
  </div>;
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
      const {revision,conversation_agent,ai_task_entity,block_sensor,allowed_targets,allowed_event_entities}=fields;
      const next=await api<Settings>("settings",{method:"PATCH",body:JSON.stringify({revision,conversation_agent,ai_task_entity,block_sensor,allowed_targets,allowed_event_entities})});
      setSaved(next);setData(next);setNotice("Settings saved. Home Assistant will synchronize automatically.");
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
  const targets=catalog.entities.filter(e=>/^(conversation|ai_task|assist_satellite)\./.test(e.entity_id));
  return <>
    <div className="page-heading"><div><h1>Settings</h1><p className="muted">Choose how Jarvis uses your Home Assistant.</p></div><button disabled={busy} onClick={()=>{if(!changed&&!policyChanged||window.confirm("Discard unsaved changes?"))void load();}}>Refresh</button></div>
    {error&&<p className="error-banner" role="alert">{error}</p>}{notice&&<p className="notice" role="status">{notice}</p>}
    <section className="panel settings-connection"><div><h2>Home Assistant connection</h2><p className="muted">{catalog.connected?"Entity catalog received from your integration.":"Waiting for the companion integration. Reload the integration or refresh this page."}</p></div><span className={catalog.connected?"settings-dot online":"settings-dot"}>{catalog.connected?"Connected":"Waiting"}</span></section>
    {data&&<section className="panel settings-section"><div className="section-head"><div><h2>AI & voice destinations</h2><p className="muted">The default selections also appear as native Home Assistant select entities.</p></div></div>
      <fieldset disabled={busy||!catalog.connected||!data.configured}>
        <div className="form-grid">
          <EntitySelect label="Default conversation agent" detail="Processes scheduled instructions when no specific destination is selected." value={data.conversation_agent} options={domain("conversation")} onChange={v=>setData({...data,conversation_agent:v})}/>
          <EntitySelect label="Default AI Task" detail="Generates data instead of starting a conversation." value={data.ai_task_entity} options={domain("ai_task")} onChange={v=>setData({...data,ai_task_entity:v})}/>
        </div>
        <EntitySelect label="Voice conversation block sensor" detail="When on, unknown or unavailable, scheduled satellite conversations are blocked. No sensor means no block." value={data.block_sensor} options={domain("binary_sensor")} onChange={v=>setData({...data,block_sensor:v})}/>
        <div className="settings-rule"><EntityPicker label="Additional allowed destinations" selected={data.allowed_targets} options={targets} onChange={v=>setData({...data,allowed_targets:v})}/><p className="muted settings-note">These are the extra agents, AI Tasks and voice satellites that can receive scheduled instructions. Defaults are automatically allowed.</p></div>
        <div className="settings-rule"><EntityPicker label="Allowed event entities" selected={data.allowed_event_entities} options={catalog.entities} onChange={v=>setData({...data,allowed_event_entities:v})}/><p className="muted settings-note">Only these entities can trigger state-change tasks. No state values are shown in this catalog.</p></div>
        <div className="actions"><button disabled={!changed} onClick={()=>setData(saved)}>Discard</button><button className="primary" disabled={!changed} onClick={()=>void saveSettings()}>Save destinations</button></div>
      </fieldset></section>}
    {policy&&<section className="panel settings-section"><h2>Autonomy & safety</h2><fieldset disabled={busy}>
      <div className="setting-item"><div><strong>Jinja rendering</strong><p className="muted">Available for administrator-authored task text and saved prompts.</p></div><span className="settings-dot online">Always on</span></div>
      <label className="setting-item"><div><strong>Allow MCP prompt execution</strong><p className="muted">Allows the AI to render explicitly shared prompts and dispatch scheduled instructions. Individual tool switches still apply.</p></div><input type="checkbox" className="setting-checkbox" checked={policy.mcp_allow_prompts} onChange={e=>setPolicy({...policy,mcp_allow_prompts:e.target.checked})}/></label>
      <label className="field">AI runs per rolling 24 hours<input type="number" min={0} max={1000} step={1} value={policy.daily_ai_limit} onChange={e=>setPolicy({...policy,daily_ai_limit:e.target.valueAsNumber})}/><small>0 pauses AI dispatch. This limit does not stop feed collection or prompt previews.</small></label>
      <div className="actions"><button disabled={!policyChanged} onClick={()=>setPolicy(savedPolicy)}>Discard</button><button className="primary" disabled={!policyChanged||!Number.isInteger(policy.daily_ai_limit)||policy.daily_ai_limit<0||policy.daily_ai_limit>1000} onClick={()=>void savePolicy()}>Save policy</button></div>
    </fieldset></section>}
  </>;
}
