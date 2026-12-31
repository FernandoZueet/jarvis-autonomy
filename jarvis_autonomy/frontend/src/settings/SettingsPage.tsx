import { useLanguage } from "../i18n/Language";
import { ActionIcon } from "../components/ActionIcon";
import { useEffect, useState } from "react";
import { api, errorMessage } from "../api";
import "./settings.css";

type Entity = {entity_id: string; name: string};
type Settings = {configured: boolean; revision: number; conversation_agent: string | null; ai_task_entity: string | null; block_sensor: string | null; allowed_targets: string[]};
type Policy = {mcp_allow_prompts: boolean; daily_ai_limit: number; bridge_configured: boolean; task_configured: boolean; mcp_configured: boolean};
type Catalog = {connected: boolean; entities: Entity[]};
function EntitySelect({label, detail, value, options, onChange}: {label:string;detail:string;value:string|null;options:Entity[];onChange:(id:string|null)=>void}) {
  const pt = useLanguage() === "pt-BR";
  return <label className="field">{label}<select value={value ?? ""} onChange={e=>onChange(e.target.value || null)}>
    <option value="">{pt ? "Não selecionado" : "Not selected"}</option>
    {value && !options.some(e=>e.entity_id===value) && <option value={value}>{value} ({pt ? "indisponível" : "not available"})</option>}
    {options.map(e=><option key={e.entity_id} value={e.entity_id}>{e.name} · {e.entity_id}</option>)}
  </select><small>{detail}</small></label>;
}
export function SettingsPage() {
  const pt = useLanguage() === "pt-BR";
  const t = (en: string, br: string) => pt ? br : en;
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
      setSaved(next);setData(next);window.dispatchEvent(new Event("jarvis-settings-saved"));setNotice(t("Settings saved. Home Assistant will synchronize automatically.", "Configurações salvas. O Home Assistant será sincronizado automaticamente."));
    }catch(e){setError(errorMessage(e));}finally{setBusy(false);}
  }
  async function savePolicy() {
    if(!policy)return;
    setBusy(true);setError("");setNotice("");
    try{
      const next=await api<Policy>("settings/policy",{method:"PUT",body:JSON.stringify({mcp_allow_prompts:policy.mcp_allow_prompts,daily_ai_limit:policy.daily_ai_limit})});
      setPolicy(next);setSavedPolicy(next);setNotice(t("Execution policy saved.", "Política de execução salva."));
    }catch(e){setError(errorMessage(e));}finally{setBusy(false);}
  }
  const domain=(prefix:string)=>catalog.entities.filter(e=>e.entity_id.startsWith(prefix+"."));
  return <>
    <div className="page-heading"><div><h1>{t("Settings", "Configurações")}</h1><p className="muted">{t("Choose how Jarvis uses your Home Assistant.", "Escolha como o Jarvis usa o Home Assistant.")}</p></div><button disabled={busy} onClick={()=>{if(!changed&&!policyChanged||window.confirm(t("Discard unsaved changes?", "Descartar alterações não salvas?")))void load();}} aria-label={t("Refresh", "Atualizar")} title={t("Refresh", "Atualizar")}><ActionIcon name="refresh" /></button></div>
    {error&&<p className="error-banner" role="alert">{error}</p>}{notice&&<p className="notice" role="status">{notice}</p>}
    <section className="panel settings-connection"><div><h2>{t("Home Assistant connection", "Conexão com o Home Assistant")}</h2><p className="muted">{catalog.connected?t("Entity catalog received from your integration.", "Catálogo de entidades recebido da integração."):t("Waiting for the companion integration. Reload the integration or refresh this page.", "Aguardando a integração. Recarregue a integração ou atualize esta página.")}</p></div><span className={catalog.connected?"settings-dot online":"settings-dot"}>{catalog.connected?t("Connected", "Conectado"):t("Waiting", "Aguardando")}</span></section>
    {data&&<section className="panel settings-section"><div className="section-head"><div><h2>{t("AI destinations", "Destinos de IA")}</h2><p className="muted">{t("The default selections also appear as native Home Assistant select entities.", "As escolhas padrão também aparecem como entidades de seleção no Home Assistant.")}</p></div></div>
      <fieldset disabled={busy||!catalog.connected||!data.configured}>
        <div className="form-grid">
          <EntitySelect label={t("Default conversation agent", "Agente de conversa padrão")} detail={t("Processes scheduled instructions when no specific destination is selected.", "Processa instruções agendadas quando nenhum destino específico é selecionado.")} value={data.conversation_agent} options={domain("conversation")} onChange={v=>setData({...data,conversation_agent:v})}/>
          <EntitySelect label={t("Default AI Task", "Tarefa de IA padrão")} detail={t("Used by Improve with AI in the Tasks and Prompts editors.", "Usada para melhorar textos com IA nos editores.")} value={data.ai_task_entity} options={domain("ai_task")} onChange={v=>setData({...data,ai_task_entity:v})}/>
        </div>
        <div className="actions"><button disabled={!changed} onClick={()=>setData(saved)}>{t("Discard", "Descartar")}</button><button className="primary" disabled={!changed} onClick={()=>void saveSettings()}>{t("Save destinations", "Salvar destinos")}</button></div>
      </fieldset></section>}
    {policy&&<section className="panel settings-section"><h2>{t("Autonomy & safety", "Autonomia e segurança")}</h2><fieldset disabled={busy}>
      <div className="setting-item"><div><strong>{t("Jinja rendering", "Renderização Jinja")}</strong><p className="muted">{t("Available for administrator-authored task text and saved prompts.", "Disponível para textos de tarefas e prompts criados pelo administrador.")}</p></div><span className="settings-dot online">{t("Always on", "Sempre ativa")}</span></div>
      <label className="setting-item"><div><strong>{t("Allow MCP prompt execution", "Permitir execução de prompts pelo MCP")}</strong><p className="muted">{t("Allows the AI to render explicitly shared prompts and dispatch scheduled instructions. Individual tool switches still apply.", "Permite renderizar prompts compartilhados e executar instruções agendadas. Os controles individuais das ferramentas continuam válidos.")}</p></div><input type="checkbox" role="switch" className="toggle-input" checked={policy.mcp_allow_prompts} onChange={e=>setPolicy({...policy,mcp_allow_prompts:e.target.checked})}/></label>
      <label className="field">{t("Scheduled AI runs per rolling 24 hours", "Execuções agendadas de IA por 24 horas móveis")}<input type="number" min={0} max={1000} step={1} value={policy.daily_ai_limit} onChange={e=>setPolicy({...policy,daily_ai_limit:e.target.valueAsNumber})}/><small>{t("0 pauses scheduled AI dispatch. Manual editor improvements, feed collection and prompt previews are independent.", "Zero pausa execuções agendadas de IA. Melhorias manuais, coleta de feeds e prévias de prompts são independentes.")}</small></label>
      <div className="actions"><button disabled={!policyChanged} onClick={()=>setPolicy(savedPolicy)}>{t("Discard", "Descartar")}</button><button className="primary" disabled={!policyChanged||!Number.isInteger(policy.daily_ai_limit)||policy.daily_ai_limit<0||policy.daily_ai_limit>1000} onClick={()=>void savePolicy()}>{t("Save policy", "Salvar política")}</button></div>
    </fieldset></section>}
  </>;
}
