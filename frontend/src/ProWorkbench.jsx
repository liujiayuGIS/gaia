import React,{useEffect,useRef,useState} from 'react';
import {Map,Layers,Plus,FolderOpen,Save,Download,Settings,Eye,EyeOff,Lock,Unlock,Table2,Globe,LocateFixed,MousePointer2,FileText,Image,Compass,Ruler,Square,AlignLeft,AlignCenter,AlignRight,Undo2,Redo2,Trash2,ChevronRight,Play,SquareTerminal,Palette,Workflow,Package,BookOpen,MessageSquare,X,Check,LoaderCircle,Upload,FileImage,Search,ChevronDown,ChevronLeft,PanelLeftClose,PanelLeftOpen,ArrowUp,Paperclip,Sun,Moon,ShieldCheck} from 'lucide-react';
import MapCanvas from './MapCanvas';
import ProcessDrawer from './ProcessDrawer';
import {FontSelect,TerrainStyles} from './CartographyStyles';
import LayerList from './LayerList';
import AssistantResize from './AssistantResize';
import QualityPane,{LayerSemantics} from './QualityPane';
import GeoprocessingPane,{algorithmName} from './GeoprocessingPane';
import LayoutEditor,{ElementProperties,elementLabel} from './LayoutEditor';
import CatalogPane from './CatalogPane';
import MemoryModal from './MemoryModal';
import {MapArtifactPreview} from './TaskResults';
import {api,post,patch,preferences,Modal,RunMessage,SettingsModal,ImportModal,MapExport} from './shared';
const appearanceDefault={theme:'light',accent:'#087f79',map:'#e8eeed',font:'system'};
const appearanceKey='geoagent-appearance-v3';
function storedAppearance(){try{return {...appearanceDefault,...JSON.parse(localStorage.getItem(appearanceKey)||'{}')}}catch{return appearanceDefault}}
const uiFonts={system:"-apple-system,BlinkMacSystemFont,'PingFang SC','Segoe UI','Microsoft YaHei UI','Noto Sans CJK SC',sans-serif",sans:"'PingFang SC','Microsoft YaHei UI','Noto Sans CJK SC',sans-serif",serif:"'Songti SC','SimSun','Noto Serif CJK SC',serif"};
function accentInk(hex){
 const luminance=color=>{const rgb=color.slice(1).match(/../g).map(x=>{const n=parseInt(x,16)/255;return n<=.04045?n/12.92:((n+.055)/1.055)**2.4});return rgb[0]*.2126+rgb[1]*.7152+rgb[2]*.0722};
 const value=luminance(/^#[0-9a-f]{6}$/i.test(hex)?hex:appearanceDefault.accent);
 return (value+.05)/(luminance('#17212b')+.05)>1.05/(value+.05)?'#17212b':'#ffffff';
}
export function Field({label,children}){return <label className="field-label">{label}{children}</label>}
export function PaneHeader({title,children}){return <header className="pane-title"><h2>{title}</h2>{children}</header>}
function Command({icon:Icon,children,onClick,disabled,small}){return <button className={'ribbon-command '+(small?'small':'')} onClick={onClick} disabled={disabled}><Icon size={small?15:23}/><span>{children}</span></button>}
const initialCode="# inputs 为绑定的数据；所有输出写入 output_dir\ng = inputs['data'].copy()\ng['area_km2'] = g.to_crs(6933).area / 1e6\npath = output_dir / 'area_result.gpkg'\ng.to_file(path, driver='GPKG')\noutputs = {'result': str(path)}\nmetrics = {'features': len(g)}";
export default function ProWorkbench(){
 const [layers,setLayers]=useState([]),[assets,setAssets]=useState([]),[exports,setExports]=useState([]),[runs,setRuns]=useState([]),[layout,setLayout]=useState(null),[caps,setCaps]=useState(null),[health,setHealth]=useState(null),[selected,setSelected]=useState(''),[view,setView]=useState('map'),[pane,setPane]=useState('data'),[modal,setModal]=useState(''),[toast,setToast]=useState(''),[busy,setBusy]=useState(''),[table,setTable]=useState(false),[tableData,setTableData]=useState(null),[coordinates,setCoordinates]=useState(null),[basemap,setBasemap]=useState(false),[revision,setRevision]=useState(0),[scene,setScene]=useState(null),[selection,setSelection]=useState([]),[command,setCommand]=useState(null),[chosen,setChosen]=useState(null),[appearance,setAppearance]=useState(storedAppearance),[mobile,setMobile]=useState('document'),[message,setMessage]=useState(''),[active,setActive]=useState(null),[catalogTab,setCatalogTab]=useState('projects'),[code,setCode]=useState(initialCode),[codePlugin,setCodePlugin]=useState('python'),[recipeName,setRecipeName]=useState(''),[name,setName]=useState('我的 GIS 工程');
 const [config,setConfig]=useState(()=>({mode:'offline',base_url:'https://api.openai.com/v1',model:'',protocol:'responses',reasoning_effort:'medium',max_output_tokens:8192,vision_enabled:true,...preferences(),api_key:''}));
 const fitRef=useRef(),timer=useRef(),layoutRef=useRef(),queue=useRef(Promise.resolve()),session=useRef(localStorage.getItem('gaia-session')||sessionStorage.getItem('geoagent-session')||crypto.randomUUID()),saveTimer=useRef(),pending=useRef({}),waiters=useRef([]);
 const writeVersion=useRef(0),settledVersion=useRef(0),committedLayout=useRef(null);
 const [layoutStyles,setLayoutStyles]=useState(null);
 const [paletteOpen,setPaletteOpen]=useState(true),[processOpen,setProcessOpen]=useState(false),[search,setSearch]=useState('');
 const [sessions,setSessions]=useState([]),[orderSaving,setOrderSaving]=useState(false);
 const [removed,setRemoved]=useState(null),[draftContext,setDraftContext]=useState(null),[visibleMessages,setVisibleMessages]=useState(10);
 const draftBeforeEdit=useRef(null);
 const sorting=useRef(false);
 const running=active&&['queued','running'].includes(active.status),layer=layers.find(x=>x.id===selected);
 const nodes=(scene?.elements||[]).map(n=>({...n,...layout?.items?.[n.id]})).concat(Object.entries(layout?.items||{}).filter(([id])=>!scene?.elements.some(n=>n.id===id)).map(([id,n])=>({id,...n})));
 function notice(text){setToast(text);clearTimeout(timer.current);timer.current=setTimeout(()=>setToast(''),7000)}
 async function refresh(){
  const version=writeVersion.current;
  const [l,a,e,r,lo]=await Promise.all(['/layers','/imports','/exports','/runs?session_id='+encodeURIComponent(session.current),'/layout'].map(p=>api(p)));
  if(!sorting.current)setLayers(l);
  setSelected(current=>l.some(x=>x.id===current)?current:l[0]?.id||'');
  setAssets(a);setExports(e);setRuns(r);
  setActive(current=>current?r.find(x=>x.id===current.id)||current:r.find(x=>['queued','running','waiting_approval','waiting_input'].includes(x.status))||null);
  api('/sessions').then(setSessions).catch(()=>{});
  if(version===writeVersion.current&&version===settledVersion.current){
   committedLayout.current=layoutRef.current=lo;setLayout(lo);
  }
  setRevision(n=>n+1);return l;
 }
 useEffect(()=>{localStorage.setItem('gaia-session',session.current);refresh().then(l=>api('/layout').then(lo=>setSelected(lo.focus_layer_id||l[0]?.id||''))).catch(e=>notice(e.message));api('/health').then(setHealth).catch(e=>notice(e.message));api('/capabilities').then(setCaps).catch(e=>notice(e.message));return()=>{clearTimeout(timer.current);clearTimeout(saveTimer.current)}},[]);
 useEffect(()=>{if(view==='layout')api('/layout/styles').then(setLayoutStyles).catch(e=>notice(e.message))},[view]);
 useEffect(()=>{localStorage.setItem(appearanceKey,JSON.stringify(appearance))},[appearance]);
 useEffect(()=>{if(!layer||!table)return;let cancelled=false;api('/layers/'+selected+'/data').then(d=>{if(!cancelled)setTableData(d)}).catch(e=>notice(e.message));return()=>{cancelled=true}},[selected,table,layers]);
 useEffect(()=>{
  if(!running)return;
  let cancelled=false,t;
  async function poll(){
   try{
    const r=await api('/runs/'+active.id);
    if(cancelled)return;
    setActive(r);
    if(!['queued','running'].includes(r.status)){
     const ls=await refresh();
     const id=r.validation?.passed?r.validation.delivery?.layer_id:null;
     if(id){setSelected(id);setTimeout(()=>fitRef.current?.(ls.find(x=>x.id===id)),150)}
     notice(r.status==='completed'?(id?'处理完成，成果已加入工程。':'任务已完成。'):r.message||'任务已停止。');
     return;
    }
   }catch(e){if(!cancelled)notice(e.message)}
   if(!cancelled)t=setTimeout(poll,850);
  }
  t=setTimeout(poll,350);
  return()=>{cancelled=true;clearTimeout(t)};
 },[active?.id,running]);
 function flushLayout(){
  clearTimeout(saveTimer.current);
  if(!Object.keys(pending.current).length)return queue.current.then(()=>layoutRef.current);
  const body=pending.current,waiting=waiters.current,version=writeVersion.current;
  pending.current={};waiters.current=[];
  const request=queue.current.catch(()=>{}).then(()=>patch('/layout',body)).then(data=>{
   committedLayout.current=data;settledVersion.current=version;
   if(version===writeVersion.current){layoutRef.current=data;setLayout(data)}
   setRevision(n=>n+1);
   waiting.forEach(({resolve})=>resolve(data));
   return data;
  },error=>{
   settledVersion.current=version;
   if(version===writeVersion.current){layoutRef.current=committedLayout.current;setLayout(layoutRef.current)}
   notice(error.message);waiting.forEach(({reject})=>reject(error));
   throw error;
  });
  queue.current=request;
  request.catch(()=>{});
  return request;
 }
 function saveLayout(changes){
  writeVersion.current+=1;
  layoutRef.current={...layoutRef.current,...changes};
  setLayout(layoutRef.current);pending.current={...pending.current,...changes};
  clearTimeout(saveTimer.current);
  const saved=new Promise((resolve,reject)=>waiters.current.push({resolve,reject}));
  saved.catch(()=>{});
  saveTimer.current=setTimeout(()=>{flushLayout().catch(()=>{})},300);
  return saved;
 }
 async function task(label,fn){if(busy)return;setBusy(label);try{return await fn()}catch(e){notice(e.message)}finally{setBusy('')}}
 async function run(body){if(running){notice('请等待当前任务结束。');return false}try{if(writeVersion.current!==settledVersion.current)await flushLayout();const r=await post('/runs',{message:'执行分析',session_id:session.current,selected_layers:selected?[selected]:[],...body});setActive({...r,status:'queued',message_input:body.message});setProcessOpen(false);notice('任务已提交。');return true}catch(e){notice(e.message);return false}}
 function replyTo(source,role,preview){
  if(running)return;
  const text=role==='user'?source.message_input:source.message;
  setDraftContext({kind:'reply',preview,truncated:text.length>4000,reference:{run_id:source.id,role,excerpt:text.slice(0,4000)}});openPane('assistant');
 }
 function editQuestion(source){
  if(running)return;
  if(draftContext?.kind!=='edit')draftBeforeEdit.current={message,context:draftContext};
  const ref=source.reply_to;setMessage(source.message_input);setDraftContext({kind:'edit',run_id:source.id,reference:ref?{run_id:ref.run_id,role:ref.role,excerpt:ref.excerpt}:undefined});openPane('assistant');
 }
 function cancelContext(){if(draftContext?.kind==='edit'&&draftBeforeEdit.current){setMessage(draftBeforeEdit.current.message);setDraftContext(draftBeforeEdit.current.context);draftBeforeEdit.current=null}else setDraftContext(null)}
 async function submitMessage(){
  if(!message.trim()||running)return;
  const extra=draftContext?.kind==='map'?{map_export_id:draftContext.export_id}:draftContext?.kind==='reply'?{reply_to:draftContext.reference}:draftContext?.kind==='edit'?{edit_of:draftContext.run_id,...(draftContext.reference?{reply_to:draftContext.reference}:{})}:{};
  if(await run({...config,message,...extra})){setMessage('');setDraftContext(null);draftBeforeEdit.current=null}
 }
 async function reanswer(source){
  await run({...config,mode:config.mode==='model'?'model':'offline',message:'重新回答：'+source.message_input.slice(0,3900),selected_layers:[],reanswer_of:source.id});openPane('assistant');
 }
 async function switchSession(id){session.current=id;localStorage.setItem('gaia-session',id);setActive(null);setRuns([]);setMessage('');setDraftContext(null);draftBeforeEdit.current=null;setVisibleMessages(10);await refresh()}
 async function newSession(){try{const value=await post('/sessions');await switchSession(value.id)}catch(e){notice(e.message)}}
 async function resumeTask(r,decision={}){try{await post('/runs/'+r.id+'/resume',{api_key:config.api_key,max_output_tokens:config.max_output_tokens??8192,...decision});setActive({...r,status:'queued',message:''})}catch(e){notice(e.message)}}
 async function cancelConfirmation(r){
  await task('取消任务',async()=>{await post('/runs/'+r.id+'/cancel');await refresh();});
 }
 function referenceMap(item){
  if(running)return;
  setDraftContext({kind:'map',export_id:item.id,preview:item.name});
  openPane('assistant');
 }
 async function editExportedMap(item,element){
  await task('打开成果布局',async()=>{
   await flushLayout();
   const value=await post('/layout/from-export/'+item.id);
   committedLayout.current=layoutRef.current=value;
   setLayout(value);setRevision(n=>n+1);setModal('');layoutView();
   setSelection(element?[element]:[]);
   setPane(element?'element':'layout');
  });
 }
 function openPane(v){if(v==='assistant'){setMobile('assistant');requestAnimationFrame(()=>document.querySelector('.assistant-composer textarea')?.focus());return}setPaletteOpen(true);setPane(v);setMobile('contents')}
 function layoutView(){setView('layout');setPaletteOpen(true);setPane('data');setMobile('document')}
 function cmd(type,extra={}){setCommand({id:crypto.randomUUID(),type,...extra})}
 function download(url,n){const a=document.createElement('a');a.href=url;a.download=n||'';a.click()}
 async function style(changes){try{const l=await patch('/layers/'+selected+'/style',changes);setLayers(old=>old.map(x=>x.id===l.id?l:x));setRevision(n=>n+1)}catch(e){notice(e.message)}}
 async function toggleVisibility(layer){try{const v=await patch('/layers/'+layer.id+'/style',{visible:layer.style.visible===false});setLayers(ls=>ls.map(x=>x.id===v.id?v:x));setRevision(n=>n+1)}catch(e){notice(e.message)}}
 async function removeLayer(target){
  await task('删除图层',async()=>{
   const result=await api('/layers/'+target.id,{method:'DELETE'});setRemoved(result);
   if(selected===target.id){setSelected(layers.find(x=>x.id!==target.id)?.id||'');setTable(false);setTableData(null)}
   await refresh();notice('已删除图层“'+target.name+'”，源数据保留。');
  });
 }
 async function undoRemove(){
  const id=removed?.removed_id;if(!id)return;
  await task('恢复图层',async()=>{await post('/layers/'+id+'/restore');await refresh();setSelected(id);setRemoved(null);notice('图层已恢复。')});
 }
 async function reorderLayers(ids){
  if(sorting.current)return false;
  sorting.current=true;setOrderSaving(true);
  const before=layers;setLayers(ids.map(id=>layers.find(l=>l.id===id)));
  try{const ordered=await patch('/layers/order',{layer_ids:ids});setLayers(current=>ordered.map(l=>current.find(x=>x.id===l.id)||l));setRevision(n=>n+1);return true}
  catch(e){setLayers(before);notice('顺序未保存：'+e.message);try{setLayers(await api('/layers'))}catch{}return false}
  finally{sorting.current=false;setOrderSaving(false)}
 }
 async function saveProject(){await task('保存工程',async()=>{await flushLayout();await post('/projects',{name,plugin_id:'qgis'});await refresh();setCatalogTab('projects');openPane('catalog');notice('QGIS 工程与数据包已保存。')})}
 function catalog(id){setCatalogTab(id);openPane('catalog')}
 useEffect(()=>{const handle=e=>{if((e.metaKey||e.ctrlKey)&&e.key.toLowerCase()==='k'){e.preventDefault();setModal('search')}};window.addEventListener('keydown',handle);return()=>window.removeEventListener('keydown',handle)},[]);
 function selectResult(id){setSelected(id);setView('map');setMobile('document');setTimeout(()=>fitRef.current?.(layers.find(l=>l.id===id)),100)}
 const searchText=search.trim().toLowerCase();
 const foundLayers=layers.filter(l=>!searchText||l.name.toLowerCase().includes(searchText)).slice(0,6);
 const foundAlgorithms=(caps?.algorithms||[]).filter(a=>searchText&&(algorithmName(a)+' '+a.id).toLowerCase().includes(searchText)).slice(0,8);
 return <div className="workbench atlas-workbench" data-view={view} data-palette={paletteOpen?'open':'closed'} data-process={processOpen?'open':'closed'} data-theme={appearance.theme} data-mobile={mobile} data-context={pane} style={{'--accent':appearance.accent,'--accent-ink':accentInk(appearance.accent),'--accent-ui':appearance.theme==='dark'?`color-mix(in srgb, ${appearance.accent} 65%, white)`:(accentInk(appearance.accent)==='#17212b'?`color-mix(in srgb, ${appearance.accent} 50%, #17302a)`:appearance.accent),'--map-ground':appearance.map,'--ui-font':uiFonts[appearance.font]||uiFonts.system}}>
 <header className="gaia-header">
  <div className="gaia-brand" title="GAIA · 地理空间人工智能助手盖亚"><img src="/gaia-icon.png" alt="GAIA 图标"/><strong>GAIA</strong></div>
  <div className="project-identity"><input aria-label="工程名称" value={name} onChange={e=>setName(e.target.value)}/><button title="工程目录" onClick={()=>catalog('projects')}><ChevronDown size={15}/></button></div>
  <nav className="document-tabs" aria-label="文档"><button className={view==='map'?'active':''} onClick={()=>{setView('map');setMobile('document')}}><Map size={15}/>地图</button><button className={view==='layout'?'active':''} onClick={layoutView}><FileText size={15}/>出图布局</button></nav>
  <button className="workspace-search" onClick={()=>{setSearch('');setModal('search')}}><Search size={15}/><span>搜索图层与工具</span><kbd>⌘ K</kbd></button>
  <div className="header-actions"><button onClick={saveProject} disabled={!!busy} title="保存 QGIS 工程"><Save size={16}/><span>保存工程</span></button><button title="外观设置" onClick={()=>openPane('appearance')}>{appearance.theme==='dark'?<Moon size={18}/>:<Sun size={18}/>}</button><button title="模型设置" onClick={()=>setModal('settings')}><Settings size={18}/></button></div>
 </header>
 <nav className="mobile-navigation" aria-label="工作区导航">{[['contents','数据与工具'],['document','地图 / 布局'],['assistant','GAIA 助手']].map(([id,t])=><button className={mobile===id?'active':''} onClick={()=>setMobile(id)} key={id}>{t}</button>)}</nav>
 <div className="workspace">
  <div className="layer-palette" aria-label={view==='layout'?'版式工具':'数据与工具'}>
<nav className="workspace-nav" aria-label="工作区面板">{[[Layers,'data','数据'],[Workflow,'analysis','工具'],[Palette,'properties','格式'],[FolderOpen,'catalog','目录']].map(([Icon,id,t])=><button className={(pane===id||(id==='properties'&&['layout','element','appearance','quality'].includes(pane)))?'active':''} aria-label={t+'面板'} key={id} onClick={()=>openPane(id)}><Icon size={16}/><span>{t}</span></button>)}</nav><aside className="contents-pane"><PaneHeader title={view==='layout'?'版式与元素':'图层'}><Layers size={15}/></PaneHeader>{view==='layout'&&layout&&<button className="layout-page-thumb" onClick={()=>setMobile('document')}><svg viewBox={'0 0 '+(scene?.width||297)+' '+(scene?.height||210)} role="img" aria-label="当前地图版式预览"><rect width="100%" height="100%" fill="white"/>{scene?.elements.filter(n=>n.visible!==false&&n.image_url).sort((a,b)=>(a.z||0)-(b.z||0)).map(n=><image key={n.id} href={n.image_url} x={n.x} y={n.y} width={n.width} height={n.height} transform={n.rotation?`rotate(${n.rotation},${n.x},${n.y})`:undefined}/>)}</svg><span><strong>当前地图版式</strong><small>{layout.paper==='custom'?`${layout.width_mm} × ${layout.height_mm} mm`:`${layout.paper} · ${layout.orientation==='portrait'?'纵向':'横向'}`}</small></span></button>}<div className="contents-context">{view==='layout'?'布局元素':'绘制顺序'}<span>{view==='layout'?nodes.length:layers.length}</span></div><div className="contents-tree">{view==='layout'?nodes.map(n=><div className={'tree-row '+(selection.includes(n.id)?'selected':'')} key={n.id}><button className="visibility" aria-label={'显示 '+elementLabel(n)} onClick={()=>cmd('update',{elementId:n.id,changes:{visible:n.visible===false}})}>{n.visible===false?<EyeOff size={14}/>:<Eye size={14}/>}</button><button className="tree-name" onClick={()=>{setSelection([n.id]);openPane('element')}}><span>{elementLabel(n)}</span></button><button className="visibility" title={n.locked?'解锁':'锁定'} onClick={()=>cmd('update',{elementId:n.id,changes:{locked:!n.locked}})}>{n.locked?<Lock size={12}/>:<Unlock size={12}/>}</button></div>):<LayerList layers={layers} selected={selected} onSelect={setSelected} onFit={l=>fitRef.current?.(l)} onStyle={id=>{setSelected(id);openPane('properties')}} onVisibility={toggleVisibility} onReorder={reorderLayers} onRemove={removeLayer} removing={!!busy||!!running} saving={orderSaving}/>}{!layers.length&&<div className="pane-empty">添加数据后，图层显示在这里。</div>}</div><div className="contents-bottom"><button onClick={()=>view==='layout'?openPane('layout'):setModal('import')}>{view==='layout'?<Settings size={14}/>:<Plus size={14}/>} {view==='layout'?'页面设置':'添加数据'}</button><button title="数据收件箱" onClick={()=>catalog('imports')}><FolderOpen size={15}/></button></div></aside>
 <aside className="right-dock">
 {pane==='quality'&&<QualityPane revision={revision} refresh={refresh} notice={notice} flushLayout={flushLayout} onAssistant={text=>{setMessage(text);openPane('assistant')}}/>}
 {pane==='analysis'&&<GeoprocessingPane capabilities={caps} layers={layers} selected={selected} running={running} run={(a,args,output,context)=>run({mode:'algorithm',message:'运行 '+a.name,algorithm_id:a.id,arguments:args,output_name:output,analysis_context:context})} chosen={chosen} setChosen={setChosen}/>}
 {pane==='properties'&&<section className="task-pane"><PaneHeader title="符号系统"/>{layer?<div className="pane-fields"><h3>{layer.name}</h3><LayerSemantics layer={layer} onSaved={refresh} notice={notice}/><Field label="图层名称"><input value={layer.name} onChange={e=>setLayers(ls=>ls.map(l=>l.id===selected?{...l,name:e.target.value}:l))} onBlur={e=>patch('/layers/'+selected+'/name',{name:e.target.value}).catch(e=>notice(e.message))}/></Field><div className="field-grid"><Field label="主色"><input aria-label="图层主色" type="color" value={layer.style.color} onChange={e=>style({color:e.target.value})}/></Field><Field label="不透明度 %"><input type="number" min="0" max="100" value={Math.round((layer.style.opacity??1)*100)} onChange={e=>style({opacity:Math.max(0,Math.min(1,Number(e.target.value)/100))})}/></Field></div>{layer.kind!=='raster'&&<><Field label="设色字段"><select value={layer.style.field||''} onChange={e=>style({field:e.target.value||null})}><option value="">单一符号</option>{layer.fields.map(f=><option key={f}>{f}</option>)}</select></Field>{layer.style.field&&<Field label="设色方式"><select value={layer.style.classification||'auto'} onChange={e=>style({classification:e.target.value})}><option value="auto">按字段类型</option><option value="categorical">分类设色</option></select></Field>}<label className="check-row"><input type="checkbox" checked={Boolean(layer.style.labels)} onChange={e=>style({labels:e.target.checked})}/>标注名称字段</label></>}<fieldset><legend>数据</legend><dl className="metadata"><dt>坐标系</dt><dd>{layer.provenance?.native_crs||layer.crs}</dd><dt>记录</dt><dd>{layer.kind==='raster'?`${layer.width} × ${layer.height}`:layer.count}</dd></dl></fieldset><Field label="导出数据"><select defaultValue="" onChange={e=>{if(e.target.value)download('/api/layers/'+selected+'/export?format='+e.target.value,layer.name);e.target.value=''}}><option value="">选择格式并下载…</option>{(layer.kind==='raster'?['tif']:['gpkg','shp','geojson','fgb','csv','kml']).map(f=><option value={f} key={f}>{f.toUpperCase()}</option>)}</select></Field></div>:<div className="pane-empty">选择一个图层。</div>}</section>}
 {(pane==='layout'||pane==='element')&&<section className="task-pane"><PaneHeader title={pane==='element'?'格式化元素':'布局设置'}/><div className="pane-tabs"><button className={pane==='layout'?'active':''} onClick={()=>setPane('layout')}>页面</button><button className={pane==='element'?'active':''} onClick={()=>setPane('element')}>元素</button></div><div className="pane-scroll">{pane==='element'?<ElementProperties nodes={nodes} selection={selection} styleOptions={layoutStyles} layout={layout} saveLayout={saveLayout} update={(elementId,changes)=>cmd('update',{elementId,changes})}/>:layout&&<div className="pane-fields"><fieldset><legend>地图字体</legend><FontSelect options={layoutStyles} value={layout.font_family} label="地图默认字体" onChange={font_family=>saveLayout({font_family})}/><p className="style-help">标题、图例与比例尺可单独设字体。目录包含本机可用字体与随附的开源中文字体。</p></fieldset><TerrainStyles layout={layout} save={saveLayout} options={layoutStyles}/><fieldset><legend>页面与地图</legend><Field label="制图插件"><select value={layout.plugin_id} onChange={e=>saveLayout({plugin_id:e.target.value})}><option value="auto">自动（优先 QGIS）</option><option value="qgis">QGIS 原生布局</option><option value="python">Python 制图</option></select></Field><Field label="出图用途"><select aria-label="出图用途" value={layout.output_profile||'general'} onChange={e=>saveLayout({output_profile:e.target.value,...(e.target.value==='general'?{paper:'A4',output_dpi:150}:{}),template_id:null})}>
 <option value="general">通用 / 自定义</option>
 {Object.entries(layoutStyles?.output_profiles||{}).map(([id,profile])=><option key={id} value={id}>{profile.label} · {profile.width_mm} × {profile.height_mm} mm</option>)}
</select></Field>
<div className="field-grid"><Field label="纸张"><select value={layout.paper} onChange={e=>saveLayout({paper:e.target.value,output_profile:'general',template_id:null})}><option>A4</option><option>A3</option><option value="custom">自定义</option></select></Field>
{layout.paper!=='custom'&&<Field label="方向"><select value={layout.orientation} onChange={e=>saveLayout({orientation:e.target.value,template_id:null})}><option value="landscape">横向</option><option value="portrait">纵向</option></select></Field>}</div>
{layout.paper==='custom'&&<div className="field-grid" key={layout.output_profile}>{[['width_mm','宽度 mm'],['height_mm','高度 mm']].map(([key,label])=><Field label={label} key={key}><input key={layout[key]} type="number" min={60} max={600} step="any" defaultValue={layout[key]} onBlur={e=>{if(e.target.validity.valid&&e.target.value&&Number(e.target.value)!==layout[key])saveLayout({[key]:Number(e.target.value),template_id:null})}}/></Field>)}</div>}
<Field label="内容模板"><select value={layout.template} onChange={e=>saveLayout({template:e.target.value,items:{},template_id:null})}><option value="standard">通用地图</option><option value="choropleth">分级设色</option><option value="terrain">地形与高程</option></select></Field><Field label="主图层"><select value={layout.focus_layer_id||''} onChange={e=>{const items={...layout.items};if(items.main_map){items.main_map={...items.main_map};delete items.main_map.layer_ids}saveLayout({focus_layer_id:e.target.value||null,items})}}><option value="">全部可见图层</option>{layers.map(l=><option key={l.id} value={l.id}>{l.name}</option>)}</select></Field>{layout.template==='standard'&&<Field label="对照图层"><select value={layout.comparison_layer_id||''} onChange={e=>saveLayout({comparison_layer_id:e.target.value||null,template_id:null})}><option value="">单张地图</option>{layers.map(l=><option key={l.id} value={l.id}>{l.name}</option>)}</select></Field>}
<Field label="固定分级断点"><input defaultValue={layout.class_breaks?.join(', ')||''} key={layout.class_breaks?.join(',')} placeholder="例如 0, 25, 50, 100" onBlur={e=>{const text=e.target.value.trim();if(text!==(layout.class_breaks?.join(', ')||''))saveLayout({class_breaks:text?text.split(/[，,\s]+/).map(Number):null})}}/></Field>
<Field label="地图投影"><input aria-label="地图投影" defaultValue={layout.map_crs||''} key={layout.focus_layer_id} placeholder="自动 / EPSG:32610" onBlur={e=>saveLayout({map_crs:e.target.value||null})}/></Field></fieldset><fieldset><legend>地图说明</legend>{[['title','标题'],['subtitle','副标题'],['summary_text','统计摘要'],['source_note','来源说明']].map(([key,label])=><Field label={label} key={key}>{key==='source_note'?<textarea value={layout[key]} onChange={e=>saveLayout({[key]:e.target.value})}/>:<input aria-label={'布局'+label} value={layout[key]} onChange={e=>saveLayout({[key]:e.target.value})}/>}</Field>)}{['legend','north_arrow','scale_bar','grid'].map((key,i)=><label className="check-row" key={key}><input type="checkbox" checked={layout[key]} onChange={e=>saveLayout({[key]:e.target.checked})}/>{['图例','指北针','比例尺','经纬网'][i]}</label>)}</fieldset></div>}</div></section>}
 {pane==='appearance'&&<section className="task-pane"><PaneHeader title="外观与色彩"/><div className="pane-fields"><fieldset><legend>工作区主题</legend><div className="theme-options">{[['light','浅色'],['dark','深色']].map(([id,t])=><button aria-pressed={appearance.theme===id} className={appearance.theme===id?'selected':''} key={id} onClick={()=>setAppearance(a=>({...a,theme:id}))}><i className={'theme-preview '+id}/>{t}{appearance.theme===id&&<Check size={14}/>}</button>)}</div></fieldset><Field label="界面字体"><select aria-label="界面字体" value={appearance.font} onChange={e=>setAppearance(a=>({...a,font:e.target.value}))}><option value="system">系统现代 · 默认</option><option value="sans">中文黑体</option><option value="serif">中文宋体</option></select></Field><p className="style-help">界面采用本机字体；地图文字可在布局中独立设置。</p><Field label="强调色"><input aria-label="工作区强调色" type="color" value={appearance.accent} onChange={e=>setAppearance(a=>({...a,accent:e.target.value}))}/></Field><div className="color-presets">{['#007ac2','#007f6b','#8a4c98','#ad4a22','#c13737'].map(c=><button key={c} style={{background:c}} aria-label={'强调色 '+c} onClick={()=>setAppearance(a=>({...a,accent:c}))}>{appearance.accent===c&&<Check size={14} color="white"/>}</button>)}</div><Field label="地图背景"><input aria-label="地图背景色" type="color" value={appearance.map} onChange={e=>setAppearance(a=>({...a,map:e.target.value}))}/></Field><p className="help">设置自动保存在此浏览器。打印纸张保持白色。</p><button onClick={()=>setAppearance(appearanceDefault)}>恢复默认</button></div></section>}
 {pane==='code'&&<section className="task-pane"><PaneHeader title="Python 分析"/><div className="pane-fields"><Field label="执行环境"><select value={codePlugin} onChange={e=>setCodePlugin(e.target.value)}><option value="python">Python · GeoPandas / Rasterio</option><option value="qgis">QGIS · PyQGIS / Processing</option></select></Field><Field label="输入数据 · data"><select value={selected} onChange={e=>setSelected(e.target.value)}>{layers.map(l=><option key={l.id} value={l.id}>{l.name}</option>)}</select></Field><Field label="分析代码"><textarea className="code-editor" aria-label="分析代码" spellCheck="false" value={code} onChange={e=>setCode(e.target.value)}/></Field><Field label="保存为自定义算法（可选）"><input value={recipeName} onChange={e=>setRecipeName(e.target.value)}/></Field><p className="help">输出写入 output_dir，执行记录保留代码和输入绑定。</p><button className="primary" disabled={running||!code.trim()} onClick={()=>run({mode:'code',message:recipeName||'执行自定义分析',plugin_id:codePlugin,code,inputs:selected?{data:selected}:{},save_as:recipeName||null})}><Play size={14}/>运行代码</button>{active&&<RunLoader run={active} download={download} onResume={resumeTask}/>}</div></section>}
 {pane==='catalog'&&<CatalogPane tab={catalogTab} setTab={setCatalogTab} revision={revision} exports={exports} assets={assets} busy={busy} running={running} task={task} refresh={refresh} notice={notice} saveProject={saveProject} layout={layout} layoutView={layoutView} modal={setModal} run={run} selected={selected} loadRecipe={r=>{setCode(r.code);setCodePlugin(r.plugin_id);setRecipeName(r.name);openPane('code')}} updateCaps={()=>api('/capabilities').then(setCaps)}/>}
 </aside>
</div>
 <main className="document-area">
 <div className="document-actions">{view==='map'?<>
  <button onClick={()=>setModal('import')}><Layers size={17}/>添加数据<ChevronDown size={13}/></button><span className="action-divider"/>
  <button onClick={()=>openPane('analysis')}><Workflow size={17}/>分析<ChevronDown size={13}/></button><span className="action-divider"/>
  <button onClick={layoutView}><FileText size={17}/>布局<ChevronDown size={13}/></button>
 </>:<>
  <button className="return-map" title="返回地图" onClick={()=>{setView('map');setMobile('document')}}><Map size={16}/></button>
  <select aria-label="插入布局元素" value="" onChange={e=>{const kind=e.target.value;if(kind==='image')setModal('picture');else cmd('add',{kind,extra:kind==='picture'?{north:true}:undefined})}}><option value="">＋ 添加元素</option>{[['label','文本'],['map','地图框'],['legend','图例'],['scale','比例尺'],['picture','指北针'],['shape','矩形'],['image','图片']].map(([id,t])=><option value={id} key={id}>{t}</option>)}</select>
  <select aria-label="对齐元素" value="" onChange={e=>cmd(e.target.value)}><option value="">对齐</option><option value="align-left">左对齐</option><option value="align-center">居中</option><option value="align-right">右对齐</option></select>
  <button onClick={()=>openPane('layout')} title="布局设置"><Settings size={16}/><span>页面</span></button>
  <button title="保存布局模板" onClick={()=>task('保存模板',async()=>{await flushLayout();await post('/layout-templates',{name:layout.title,plugin_id:'qgis'});await refresh();notice('布局模板已保存。')})}><Save size={16}/><span>存为模板</span></button>
 </>}<button className="map-check" onClick={()=>openPane('quality')} title="检查出图"><ShieldCheck size={16}/><span>检查出图</span></button>{view==='layout'&&<button className="primary layout-export" title="导出布局" aria-label="导出布局" onClick={()=>setModal('export')}><Download size={16}/>导出</button>}</div>
 <button className="palette-toggle" title={paletteOpen?'收起数据面板':'展开数据面板'} aria-expanded={paletteOpen} onClick={()=>{setPaletteOpen(v=>!v)}}>{paletteOpen?<PanelLeftClose size={17}/>:<PanelLeftOpen size={17}/>}</button>
 {view==='map'&&<div className="map-utilities" aria-label="地图操作"><button onClick={()=>fitRef.current?.(layer)} title="缩放至图层"><LocateFixed size={18}/></button><button onClick={()=>setTable(v=>!v)} title="属性表" aria-pressed={table}><Table2 size={18}/></button><button onClick={()=>setBasemap(v=>!v)} title="切换底图" aria-label="切换底图" aria-pressed={basemap}><Globe size={18}/></button><button onClick={()=>openPane('code')} title="Python 分析"><SquareTerminal size={18}/></button></div>}
<div className="document-body">{view==='map'?<div className="map-document"><MapCanvas layers={layers} selected={selected} onSelect={setSelected} fitRef={fitRef} basemap={basemap} background={appearance.theme==='dark'&&appearance.map===appearanceDefault.map?'#142938':appearance.map} onReady={()=>{}} onError={notice} onMove={setCoordinates} onView={s=>post('/view',s).catch(()=>{})}/>{!layers.length&&<div className="map-empty"><Map size={30}/><strong>创建地图</strong><p>导入矢量或栅格数据，开始分析与制图。</p><button className="primary" onClick={()=>setModal('import')}><Plus size={15}/>添加地理数据</button><button onClick={()=>task('加载示例',async()=>{await post('/demo');await refresh()})}>加载演示数据</button></div>}<div className="map-caption">{layer?.name||'地图视图'}<small>EPSG:3857 · 交互预览</small></div><ProcessDrawer run={active||runs[0]} open={processOpen} setOpen={setProcessOpen} onAssistant={()=>openPane('assistant')} onLayer={selectResult}/></div>:layout&&<LayoutEditor layout={layout} revision={revision} save={saveLayout} onScene={setScene} selection={selection} setSelection={ids=>{setSelection(ids);if(ids.length){setPane('element');setPaletteOpen(true)}}} command={command} notice={notice}/>}
 {table&&layer?.kind!=='raster'&&<section className="attribute-dock"><header><span><Table2 size={14}/>{layer?.name} · 属性表</span><button aria-label="关闭属性表" onClick={()=>setTable(false)}><X size={14}/></button></header><div className="table-scroll"><table><thead><tr><th>#</th>{layer?.fields.map(f=><th key={f}>{f}</th>)}</tr></thead><tbody>{tableData?.features.slice(0,200).map((f,i)=><tr key={i}><td>{i+1}</td>{layer?.fields.map(k=><td key={k}>{String(f.properties[k]??'')}</td>)}</tr>)}</tbody></table></div><footer>{layer?.count} 条记录 · 最多预览 200 条</footer></section>}</div></main>
 <AssistantResize/><aside className="assistant-dock" id="gaia-assistant"><section className="task-pane assistant-pane"><PaneHeader title="GAIA 助手"><img className="assistant-avatar" src="/gaia-icon.png" alt=""/><button title="项目与记忆" onClick={()=>setModal('memory')}><BookOpen size={14}/></button><button title="模型设置" onClick={()=>setModal('settings')}><Settings size={14}/></button></PaneHeader><div className="session-controls"><select aria-label="助手会话" value={session.current} disabled={!!running} onChange={e=>switchSession(e.target.value)}>{!sessions.some(s=>s.id===session.current)&&<option value={session.current}>当前会话</option>}{sessions.map(s=><option key={s.id} value={s.id}>{s.title}</option>)}</select><button title="新建会话" disabled={!!running} onClick={newSession}><Plus size={14}/></button></div><div className="assistant-context"><span className="connection-dot"/><span>{config.mode==='model'?(config.model||'连接模型后开始'):'离线指令 · 可切换模型'}</span><button onClick={()=>setModal('settings')}>配置</button></div><div className="assistant-history">{runs.length>visibleMessages&&<button className="older-messages" onClick={()=>setVisibleMessages(n=>n+10)}>显示更早的消息</button>}{(active?[...runs.filter(r=>r.id!==active.id).slice(0,visibleMessages-1).reverse(),active]:runs.slice(0,visibleMessages).reverse()).map(r=><RunLoader key={r.id} run={r} download={download} onResume={resumeTask} onReply={replyTo} onEdit={editQuestion} onReanswer={reanswer} onNotice={notice} onCancel={cancelConfirmation} layers={layers} onLayer={selectResult} onPreviewMap={item=>setModal({type:'artifact',item})} onReferenceMap={referenceMap} busy={!!running}/>)}{!runs.length&&!active&&<div className="assistant-welcome"><h3>从一个地理问题开始</h3><p>导入数据，告诉 GAIA 你想分析什么。处理过程、工具调用和成果都留在这里。</p><div className="starter-actions">{['检查当前图层的坐标系与字段','把指北针放到右上角，导出 PDF'].map(text=><button key={text} onClick={()=>setMessage(text)}>{text}<ChevronRight size={13}/></button>)}</div></div>}</div><form className="assistant-composer" onSubmit={e=>{e.preventDefault();submitMessage()}}><div className="composer-context"><Layers size={12}/><span>{layer?.name||'选择图层或添加数据'}</span></div><small>{config.mode==='model'?(config.model||'请设置模型'):'离线指令模式'} · {selected?'已绑定选中图层':'未选择图层'}</small><div className="composer-reference" hidden={!draftContext}>{draftContext&&<><div><strong>{draftContext.kind==='map'?'修改这张地图':draftContext.kind==='edit'?'编辑提问 · 将作为新任务执行':'回复引用 · '+(draftContext.reference.role==='user'?'你的提问':'GAIA 回答')+(draftContext.truncated?'（节选）':'')}</strong><span>{draftContext.kind==='edit'?'原任务与图层保留，发送后按新要求处理。':draftContext.preview||draftContext.reference?.excerpt}</span></div><button type="button" aria-label="取消引用或编辑" onClick={cancelContext}><X size={14}/></button></>}</div><textarea maxLength={4000} aria-label="自然语言任务" value={message} onChange={e=>setMessage(e.target.value)} onKeyDown={e=>{if((e.metaKey||e.ctrlKey)&&e.key==='Enter'&&message.trim()&&!running){e.preventDefault();submitMessage()}}} placeholder={draftContext?.kind==='map'?'例如：把图例放到右下角，另存汇报版':'描述分析或制图要求…'}/><div className="composer-actions"><button type="button" title="添加数据附件" onClick={()=>setModal('import')}><Paperclip size={17}/></button><span>⌘ / Ctrl + Enter 发送</span></div>{running?<button type="button" onClick={()=>post('/runs/'+active.id+'/cancel')}><Square size={13}/>停止任务</button>:<button className="primary" disabled={!message.trim()}><Play size={13}/>{draftContext?.kind==='edit'?'发送新任务':'发送任务'}</button>}</form></section></aside>

</div>
 <footer className="statusbar"><span>{busy||running?<><LoaderCircle size={12} className="spin"/>{busy||'正在处理'}…</>:<><Check size={12}/>就绪</>}</span><span>{layers.length} 个图层</span><span className="status-engine">{caps?.qgis_engine&&caps.qgis_engine!=='not available'?'QGIS '+caps.qgis_engine:'Python 引擎'}</span><span className="status-coordinates">{coordinates?coordinates.map(n=>n.toFixed(5)).join('，')+' °':'地理坐标 WGS 84'}</span><button onClick={()=>openPane('assistant')}><MessageSquare size={13}/>助手</button></footer>
 {toast&&<div className="toast" role="status"><span>{toast}</span>{removed&&toast.startsWith('已删除图层')&&<button onClick={undoRemove} disabled={!!busy}>撤销删除</button>}<button aria-label="关闭提示" onClick={()=>setToast('')}><X size={15}/></button></div>}
 {modal==='search'&&<Modal title="搜索图层与工具" close={()=>setModal('')}><div className="command-search"><Search size={19}/><input autoFocus aria-label="全局搜索" placeholder="输入图层名称或算法，如缓冲区、坡度…" value={search} onChange={e=>setSearch(e.target.value)}/></div><div className="command-results">{foundLayers.length>0&&<h3>当前图层</h3>}{foundLayers.map(l=><button key={l.id} onClick={()=>{selectResult(l.id);setModal('')}}><Layers size={17}/><span>{l.name}<small>{l.provenance?.native_crs||l.crs}</small></span><ArrowUp size={14}/></button>)}{foundAlgorithms.length>0&&<h3>地理处理</h3>}{foundAlgorithms.map(a=><button key={a.id} onClick={()=>{setChosen(a);openPane('analysis');setModal('')}}><Workflow size={17}/><span>{algorithmName(a)}<small>{a.plugin_id} · {a.category}</small></span></button>)}{searchText&&!foundLayers.length&&!foundAlgorithms.length&&<p className="pane-empty">没有匹配的图层或工具，试试更短的名称。</p>}{!searchText&&<p className="search-hint">搜索现有图层，或输入算法名称直接打开参数表。</p>}</div></Modal>}
 {modal==='memory'&&<MemoryModal close={()=>setModal('')} notice={notice}/>}
 {modal==='settings'&&<SettingsModal config={config} setConfig={setConfig} health={health} close={()=>setModal('')} notice={notice}/>}
 {(modal==='import'||modal?.type==='import')&&<ImportModal asset={modal.asset} close={()=>setModal('')} onComplete={async l=>{const ls=await refresh();if(l){setSelected(l.id);setTimeout(()=>fitRef.current?.(ls.find(x=>x.id===l.id)),250)}}} onAssistant={text=>{setMessage(text);openPane('assistant')}} notice={notice}/>}
 {modal==='export'&&<MapExport layout={layout} flushLayout={flushLayout} close={()=>setModal('')} notice={notice} completed={async item=>{download(item.url,item.name);await refresh()}}/>}
 {modal?.type==='artifact'&&<MapArtifactPreview
  item={modal.item}
  project={exports.find(file=>file.project_id===modal.item.project_id&&file.format==='zip'&&file.role==='project')}
  close={()=>setModal('')} download={download} onEdit={editExportedMap} notice={notice}
  onVariant={async item=>{setModal(current=>current?.type==='artifact'?{type:'artifact',item}:current);await refresh()}}/>}
 {modal==='picture'&&<Modal title="插入布局图片" close={()=>setModal('')}><p>选择 PNG、JPEG 或 SVG，加入布局后可拖动调整。</p><input type="file" accept=".png,.jpg,.jpeg,.svg" onChange={e=>task('插入图片',async()=>{const file=e.target.files[0];if(!file)return;const b=new FormData();b.append('files',file);const a=await api('/imports',{method:'POST',body:b});setModal('');layoutView();cmd('add',{kind:'picture',extra:{asset_id:a.id}})})}/></Modal>}
 </div>
}
function RunLoader({run,download,onResume,...actions}){const [data,setData]=useState(run);useEffect(()=>{if(run.events){setData(run);return}let cancelled=false;api('/runs/'+run.id).then(r=>{if(!cancelled)setData(r)}).catch(()=>{});return()=>{cancelled=true}},[run]);return <RunMessage run={data} download={download} onResume={onResume} {...actions}/>}
