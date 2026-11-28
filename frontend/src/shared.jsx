import React,{useEffect,useRef,useState} from 'react';
import {createRoot} from 'react-dom/client';
import {QualityDetails} from './QualityPane';
import ChatContent from './ChatContent';
import MessageActions from './MessageActions';
import {RunDeliverables,TaskConfirmation} from './TaskResults';
import {Layers3,Compass,Map,Database,Workflow,LayoutTemplate,Settings2,Plus,Upload,Eye,EyeOff,Scan,ChevronDown,ChevronRight,ArrowUp,ArrowDownToLine,Check,ShieldCheck,Clock3,X,LoaderCircle,Square,Paperclip,Search,SlidersHorizontal,Maximize2,Globe2,FileImage,Activity,Box,Image,FolderOpen,PanelBottom,CheckCircle2,AlertTriangle,FileText,ChevronLeft,Braces} from 'lucide-react';



export async function api(path,options={}){
 let r;try{r=await fetch('/api'+path,{...options,headers:options.body instanceof FormData?{}:{'Content-Type':'application/json',...options.headers}})}catch{throw new Error('本地服务未连接，请运行 start.sh 后重试。')}
 const type=r.headers.get('content-type')||'';let data;
 if(type.includes('json'))data=await r.json();else throw new Error('服务响应格式异常，请检查本地服务。');
 if(!r.ok)throw new Error(typeof data.detail==='string'?data.detail:JSON.stringify(data.detail||data));return data;
}
const post=(p,b={})=>api(p,{method:'POST',body:JSON.stringify(b)}),patch=(p,b)=>api(p,{method:'PATCH',body:JSON.stringify(b)});
const names={confirm_task:'确认分析条件',remove_layer:'删除图层',restore_layer:'恢复图层',list_removed_layers:'读取可恢复图层',list_layers:'读取图层',inspect_layer:'检查数据与坐标系',buffer_points:'生成距离缓冲区',count_points:'范围内 POI 统计',style_layer:'更新地图样式',search_algorithms:'检索 GIS 算法',get_algorithm:'读取算法契约',run_algorithm:'执行空间算法',list_imports:'检查数据收件箱',inspect_import:'检查文件与子图层',import_data:'导入地理数据',get_layout:'读取制图布局',update_layout:'调整制图布局',export_map:'导出地图',export_data:'导出数据',update_task_plan:'制定执行计划',zoom_to_layer:'定位结果图层',query_features:'查看属性样本'};
const pref='geoagent-preferences-v1';
function preferences(){try{return JSON.parse(localStorage.getItem(pref))||{}}catch{return {}}}
function typeLabel(l){return l.kind==='raster'?'栅格':l.geometry_types?.some(x=>x.includes('Polygon'))?'面':l.geometry_types?.some(x=>x.includes('Line'))?'线':'点'}
function allBounds(layers){const bs=layers.filter(x=>x.count>0).map(x=>x.bounds);return bs.length?[Math.min(...bs.map(x=>x[0])),Math.min(...bs.map(x=>x[1])),Math.max(...bs.map(x=>x[2])),Math.max(...bs.map(x=>x[3]))]:null}
function Modal({title,close,children,wide=false}){
 const dialog=useRef();useEffect(()=>{dialog.current?.showModal();return()=>dialog.current?.close()},[]);
 return <dialog ref={dialog} className={'modal '+(wide?'modal-wide':'')} aria-label={title} onCancel={e=>{e.preventDefault();close()}} onClick={e=>{if(e.target===e.currentTarget){const r=e.currentTarget.getBoundingClientRect();if(e.clientX<r.left||e.clientX>r.right||e.clientY<r.top||e.clientY>r.bottom)close()}}}><header><h2>{title}</h2><button className="icon" aria-label="关闭弹窗" onClick={close}><X size={18}/></button></header>{children}</dialog>
}
function RunMessage({run,download,onResume,onReply,onEdit,onReanswer,onNotice,onCancel,
 layers,onLayer,onPreviewMap,onReferenceMap,busy}){
 const userBody=useRef(),answerBody=useRef();
 const [feedback,setFeedback]=useState(run.feedback?.value||null),[deciding,setDeciding]=useState(false);
 useEffect(()=>setFeedback(run.feedback?.value||null),[run.id,run.feedback?.value]);
 async function rate(value){
  try{const result=await patch('/runs/'+run.id+'/feedback',{value});setFeedback(result?.value||null)}
  catch(e){onNotice?.(e.message)}
 }
 async function proceed(decision={}){
  setDeciding(true);
  try{await onResume?.(run,decision)}finally{setDeciding(false)}
 }
 const tools=run.events?.filter(e=>e.type==='tool_completed')||[];
 const plan=run.events?.filter(e=>e.type==='plan_updated').at(-1),usage=run.events?.filter(e=>e.type==='model_completed')||[];
 const delivery=run.validation?.delivery;
 const legacyFiles=delivery?[]:tools.flatMap(e=>{
  const data=e.data.result?.data;
  return data?[...(data.url?[data]:[]),...(data.artifacts||[])]:[];
 });
 const active=['queued','running'].includes(run.status);
 const statusText={completed:'运行已结束',failed:'执行失败',waiting_approval:'等待审批',waiting_input:'等待确认',
  interrupted:'执行中断',needs_attention:'需要检查成果',cancelled:'任务已停止'};
 return <div className="conversation" id={"conversation-"+run.id} data-run-id={run.id}>
  {run.reply_to&&<details className="message-reply-reference"><summary>引用{run.reply_to.role==='user'?'提问':'GAIA 回复'}{run.reply_to.excerpt_truncated?'（节选）':''}</summary><blockquote>{run.reply_to.excerpt}</blockquote></details>}
  {run.edit_of&&<p className="message-origin">根据原提问编辑的新任务</p>}
  {run.reanswer_of&&<p className="message-origin">重新整理原任务的回答 · 本轮不执行 GIS 工具</p>}
  {run.map_export_id&&<p className="message-origin">基于已保存的地图成果</p>}
  <div ref={userBody} className="user-message">{run.message_input}</div>
  <MessageActions run={run} role="user" bodyRef={userBody} onReply={onReply} onEdit={onEdit} onNotice={onNotice} busy={busy}/>
  <div className="message-author"><span><Compass size={14}/></span>GAIA<span>{run.mode==='model'?'模型执行':'本地工具'}</span></div>
  {plan&&<div className="plan"><strong>执行计划</strong>{plan.data.steps.map((step,i)=><div key={i}><span>{step.status==='completed'?<Check size={12}/>:i+1}</span>{step.title}</div>)}</div>}
  {tools.length>0&&<details className="trace"><summary><Workflow size={14}/>{tools.length} 项工具操作<ChevronDown size={13}/></summary>
   {tools.map(e=><details key={e.seq} className={'trace-step '+(!e.data.result.success?'failed':'')}><summary>{e.data.result.success?<Check size={13}/>:<AlertTriangle size={13}/>}<span>{names[e.data.name]||e.data.name}</span><small>{e.data.duration_ms} ms</small><ChevronRight size={11}/></summary><pre>{JSON.stringify(e.data.result,null,2)}</pre></details>)}
  </details>}
  {run.events?.some(e=>e.type==='validation_completed')&&<div className="validation"><ShieldCheck size={13}/>数据与结果约束检查已执行</div>}
  {run.message?<div ref={answerBody} className={'response-text message-markdown '+(['failed','needs_attention'].includes(run.status)?'error-text':'')}><ChatContent text={run.message} onNotice={onNotice}/></div>:
   active&&<div className="thinking"><LoaderCircle size={14} className="spin"/>正在推理、检索工具或处理数据…</div>}
  {delivery&&<RunDeliverables {...{delivery,passed:run.validation.passed,layers,download,onLayer,onPreviewMap,onReferenceMap,busy}}/>}
  {legacyFiles.map((item,i)=><button key={i} className="artifact-link" onClick={()=>download(item.url,item.name)}><FileImage size={18}/><span>{item.name||'下载成果'}</span><ArrowDownToLine size={14}/></button>)}
  {run.status==='waiting_input'&&run.pending_confirmation&&<TaskConfirmation key={run.pending_confirmation.id} confirmation={run.pending_confirmation} proceed={proceed} busy={deciding||busy} onCancel={()=>onCancel?.(run)}/>}
  {run.status==='waiting_approval'&&run.pending_approval&&<div className="approval-card" role="status">
   <strong>需要你的确认</strong><p>{run.pending_approval.reason}</p>
   <details><summary>查看操作、输入与代码</summary><pre>{JSON.stringify(run.pending_approval.arguments,null,2)}</pre></details>
   <div className="dialog-actions"><button disabled={deciding} onClick={()=>proceed({approval_id:run.pending_approval.id,approved:false})}>拒绝</button><button className="primary" disabled={deciding} onClick={()=>proceed({approval_id:run.pending_approval.id,approved:true})}>允许本次操作</button></div>
  </div>}
  {['interrupted','failed','cancelled'].includes(run.status)&&run.checkpoint_version===1&&run.resumable!==false&&<button className="resume-task" disabled={deciding} onClick={()=>proceed()}>从检查点继续</button>}
  {run.validation&&<>
   <div className={run.validation.passed?'validation':'connection-result connection-error'}>{run.reanswer_of?'只读回答 · 未重复执行 GIS 任务':run.validation.passed?'已覆盖的验收检查通过':'成果验收未通过'}{run.validation.warnings?.length>0&&<p>{run.validation.warnings.join('；')}</p>}</div>
   <QualityDetails report={run.validation}/>
   {run.validation.unverified?.length>0&&<span className="quality-scope-note">仍有未验证项，详见核验记录。</span>}
  </>}
  {run.message&&!active&&<MessageActions run={run} role="assistant" bodyRef={answerBody} onReply={onReply} onReanswer={onReanswer} onFeedback={rate} feedback={feedback} onNotice={onNotice} busy={busy}/>}
  {!active&&<div className="message-footer"><span>{statusText[run.status]}{usage.length>0&&` · ${usage.length} 轮模型请求`}</span><a href={`/api/runs/${run.id}/export`} download>运行记录</a></div>}
 </div>;
}

function SettingsModal({config,setConfig,health,close,notice}){const [testing,setTesting]=useState(false),[result,setResult]=useState(null);const change=(key,value)=>{setConfig(c=>({...c,[key]:value}));setResult(null)};async function test(){setTesting(true);setResult(null);try{const r=await post('/model/test',{base_url:config.base_url,model:config.model,api_key:config.api_key,protocol:config.protocol,reasoning_effort:config.reasoning_effort,max_output_tokens:config.max_output_tokens??8192});setResult({ok:true,message:r.message})}catch(e){setResult({ok:false,message:e.message})}finally{setTesting(false)}}return <Modal title="模型与运行设置" close={close}><form onSubmit={e=>{e.preventDefault();const {api_key,...safe}=config;localStorage.setItem(pref,JSON.stringify(safe));close();notice('模型设置已应用；密钥仅保存在当前页面内存。')}}><div className="mode-picker">{[['offline','离线指令','有限命令，无需密钥'],['model','连接模型','推理与工具调用']].map(([v,t,d])=><button disabled={testing} type="button" className={config.mode===v?'selected':''} key={v} onClick={()=>change('mode',v)}><strong>{t}</strong><small>{d}</small></button>)}</div>{config.mode==='model'&&<><label className="field-label">API 根地址<input required disabled={testing} value={config.base_url} onChange={e=>change('base_url',e.target.value)}/></label><label className="field-label">模型名称<input required disabled={testing} value={config.model} onChange={e=>change('model',e.target.value)}/></label><div className="two-fields"><label className="field-label">接口协议<select disabled={testing} value={config.protocol} onChange={e=>change('protocol',e.target.value)}><option value="auto">自动选择</option><option value="responses">Responses</option><option value="chat_completions">Chat Completions</option></select></label><label className="field-label">推理强度<select disabled={testing} value={config.reasoning_effort} onChange={e=>change('reasoning_effort',e.target.value)}>{['low','medium','high'].map(x=><option key={x}>{x}</option>)}</select></label></div><label className="field-label">每轮输出预算<select aria-label="每轮输出预算" disabled={testing} value={config.max_output_tokens??8192} onChange={e=>change('max_output_tokens',Number(e.target.value))}>{[2048,4096,8192,16384,32768].map(n=><option key={n} value={n}>{n.toLocaleString()} tokens</option>)}</select></label><p className="help compact">预算包含推理与回答，需在服务商支持范围内。触及上限时，可提高预算后从检查点继续。</p><label className="check-row"><input type="checkbox" checked={config.vision_enabled!==false} onChange={e=>change('vision_enabled',e.target.checked)}/>允许发送地图预览进行视觉审阅（模型须支持图像）</label><label className="field-label">API Key<input disabled={testing} type="password" autoComplete="off" value={config.api_key} placeholder={health?.model_configured?'可使用服务端已配置密钥':'输入服务商密钥'} onChange={e=>change('api_key',e.target.value)}/></label><p className="help">OpenAI 自动使用 Responses，保留工具链中的推理项。密钥不落盘。模型会接收任务、图层摘要和工具结果，完整地理文件保存在本机。</p><button type="button" className="button secondary" disabled={testing} onClick={test}>{testing?<LoaderCircle size={14} className="spin"/>:<ShieldCheck size={14}/>}测试连接</button><p className="help compact">测试会发起一次短模型请求，可能产生少量 API 用量。</p>{result&&<div role="status" className={'connection-result '+(result.ok?'connection-ok':'connection-error')}>{result.message}</div>}</>}<button className="button primary full" type="submit" disabled={testing}>应用设置</button></form></Modal>}

function ImportModal({asset:initial,close,onComplete,onAssistant,notice}){
 const [asset,setAsset]=useState(initial||null),[files,setFiles]=useState([]),[resource,setResource]=useState(initial?.resources?.[0]?.path||''),[sublayer,setSublayer]=useState(''),[crs,setCrs]=useState(''),[encoding,setEncoding]=useState(''),[repair,setRepair]=useState(true),[imported,setImported]=useState(null),[busy,setBusy]=useState(false),[error,setError]=useState('');
 async function stage(){
  if(asset)return asset;
  if(!files.length)throw new Error('请先选择文件。');
  const b=new FormData();for(const f of files)b.append('files',f);
  const a=await api('/imports',{method:'POST',body:b});setAsset(a);setResource(a.resources.length===1?a.resources[0]?.path||'':'');await onComplete();return a;
 }
 async function act(natural){
  setBusy(true);setError('');
  try{
   const a=await stage();
   if(a.resources.length>1&&!resource)throw new Error('检测到多个数据资源，请在下方选择后再次导入。');
   const chosen=resource||a.resources[0]?.path;
   const shp=chosen?.toLowerCase().endsWith('.shp');
   if(natural){
    onAssistant(`请检查并导入 ${a.name}，数据资源为 ${chosen}${sublayer?'，子图层为 '+sublayer:''}${crs?'，坐标系为 '+crs:''}${shp&&encoding?'，文字编码为 '+encoding:''}${shp?(repair?'；允许为截断字段名生成有记录的安全别名，保留原文件并告知需要核对的字段':'；不允许修复字段名'):''}`);close();return;
   }
   const l=await post('/imports/'+a.id+'/load',{resource:chosen,sublayer:sublayer||null,source_crs:crs||null,encoding:shp?(encoding||null):null,repair_truncated_fields:repair});
   await onComplete(l);
   if(l.import_warnings?.length){setImported(l);return;}
   close();notice('数据已导入并加入图层。');
  }catch(e){setError(e.message)}finally{setBusy(false)}
 }
 const item=asset?.resources.find(x=>x.path===resource);
 const isShp=item?.path.toLowerCase().endsWith('.shp')||(!asset&&files.some(f=>f.name.toLowerCase().endsWith('.shp')));
 const issues=item?.shapefile_text?.field_name_issues||[];
 return <Modal title="添加地理数据" close={close}>
  <div className="upload-drop" onDragOver={e=>e.preventDefault()} onDrop={e=>{e.preventDefault();if(imported)return;setFiles([...e.dataTransfer.files]);setAsset(null)}}><Upload size={28}/><strong>{asset?asset.name:files.length?files.map(x=>x.name).join(', '):'拖放文件，或点击选择'}</strong><span>SHP / ZIP · GeoTIFF · GeoPackage · GeoJSON · CSV</span><label className="button secondary">选择文件<input hidden type="file" multiple disabled={busy||!!imported} onChange={e=>{setFiles([...e.target.files]);setAsset(null);setError('')}}/></label></div>
  <p className="help">Shapefile 请同时选择 .shp/.shx/.dbf/.prj/.cpg，或上传 ZIP；可一次上传配套文件。上限 250 MB。</p>
  {asset&&<><label className="field-label">数据资源<select disabled={busy||!!imported} value={resource} onChange={e=>{setResource(e.target.value);setSublayer('');setError('')}}><option value="">选择资源</option>{asset.resources.map(x=><option key={x.path}>{x.path}</option>)}</select></label>{item?.sublayers?.length>1&&<label className="field-label">子图层<select disabled={busy||!!imported} value={sublayer} onChange={e=>setSublayer(e.target.value)}><option value="">请选择</option>{item.sublayers.map(x=><option key={x}>{x}</option>)}</select></label>}</>}
  <label className="field-label">输入坐标系（文件缺失时填写）<input disabled={busy||!!imported} value={crs} onChange={e=>setCrs(e.target.value)} placeholder="优先使用文件声明，例如 EPSG:4326"/></label>
  {isShp&&<><label className="field-label">Shapefile 文字编码<select aria-label="Shapefile 文字编码" disabled={busy||!!imported} value={encoding} onChange={e=>{setEncoding(e.target.value);setError('')}}><option value="">自动（优先 .cpg / DBF 声明）</option>{['UTF-8','GBK','GB18030','BIG5','CP1252'].map(value=><option key={value}>{value}</option>)}</select></label><label className="check-row"><input type="checkbox" disabled={busy||!!imported} checked={repair} onChange={e=>setRepair(e.target.checked)}/>为截断字段名生成安全别名，保留原文件</label><p className="help">只修复能明确识别的字段名截断；属性值不做有损替换。完整原名无法恢复，导入后须核对别名含义。</p>{issues.length>0&&!imported&&<p role="status" className="help">检测到 {issues.length} 个字段名存在编码问题：{issues.every(x=>x.truncated)?'符合多字节字符被长度限制截断的特征。':'请核对实际文字编码，系统不会猜测或丢弃属性值。'}</p>}</>}
  {imported&&<div role="status" className="connection-result"><strong>数据已导入，字段名需要核对</strong>{imported.import_warnings.map((warning,i)=><p key={i}>{warning}</p>)}</div>}
  {error&&<div role="alert" className="connection-result connection-error">{error}</div>}
  <div className="dialog-actions">{imported?<button className="button primary" onClick={close}>完成</button>:<><button className="button secondary" disabled={busy} onClick={()=>act(true)}>交给助手导入</button><button className="button primary" disabled={busy} onClick={()=>act(false)}>{busy?<LoaderCircle size={14} className="spin"/>:<Plus size={14}/>}直接导入</button></>}</div>
 </Modal>
}

function MapExport({layout,flushLayout,close,completed,notice}){
 const [format,setFormat]=useState('pdf'),[dpi,setDpi]=useState(null),[busy,setBusy]=useState(false),[error,setError]=useState('');
 const [additional,setAdditional]=useState([]);
 const options=[['pdf','PDF'],['svg','SVG'],['png','PNG'],['jpeg','JPG'],['tiff','TIFF']];
 const formats=[...new Set([format,...additional])];
 async function exportIt(){
  setBusy(true);setError('');
  try{
   const saved=await flushLayout();
   const selection=formats.length>1?{formats}:{format};
   const item=await post('/layout/export',{...selection,dpi:dpi??saved.output_dpi,changes:saved});
   await completed(item.bundle||item);close();notice(formats.length>1?'多格式地图已导出，可在成果文件中分别下载。':'地图已导出并保存在成果文件中。');
  }catch(e){setError(e.message)}
  finally{setBusy(false)}
 }
 const size=layout?.paper==='custom'?`${layout.width_mm} × ${layout.height_mm} mm`:`${layout?.paper} · ${layout?.orientation==='portrait'?'纵向':'横向'}`;
 return <Modal title="导出地图成果" close={close}>
  <div className="export-preview-title"><FileImage size={25}/><div><strong>{layout?.title}</strong><small>{size}</small></div></div>
  <div className="two-fields">
   <label className="field-label">文件格式<select value={format} onChange={e=>setFormat(e.target.value)}>{options.map(([id,label])=><option value={id} key={id}>{label}</option>)}</select></label>
   <label className="field-label">分辨率<select value={dpi??layout?.output_dpi??150} onChange={e=>setDpi(Number(e.target.value))}>{[100,150,200,300].map(d=><option value={d} key={d}>{d} DPI</option>)}</select></label>
  </div>
  <fieldset className="export-also"><legend>同时导出</legend>
   {options.filter(([id])=>id!==format).map(([id,label])=><label key={id} className="check-row">
    <input type="checkbox" checked={additional.includes(id)}
     onChange={e=>setAdditional(items=>e.target.checked?[...items,id]:items.filter(item=>item!==id))}/>{label}
   </label>)}
  </fieldset>
  {error&&<div className="connection-result connection-error" role="alert">{error}</div>}
  <button className="button primary full" disabled={busy} onClick={exportIt}>{busy?<LoaderCircle className="spin" size={15}/>:<ArrowDownToLine size={15}/>}导出并下载{formats.length>1?' ZIP':''}</button>
 </Modal>;
}

export {post,patch,Modal,RunMessage,SettingsModal,ImportModal,MapExport,preferences,names as toolNames};
