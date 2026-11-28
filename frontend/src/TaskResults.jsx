import React,{useEffect,useState} from 'react';
import {ArrowDownToLine,FileImage,Layers,LoaderCircle,LocateFixed,MessageSquare,PenLine,ShieldCheck} from 'lucide-react';
import {api,Modal,post} from './shared';

const formatLabel=format=>format==='jpeg'?'JPG':format?.toUpperCase();

export function TaskConfirmation({confirmation,proceed,busy,onCancel}){
 const [values,setValues]=useState({});
 const fields=confirmation.fields;
 return <form className="approval-card task-confirmation" onSubmit={e=>{
  e.preventDefault();
  proceed({confirmation_id:confirmation.id,values});
 }}>
  <strong>确认分析条件</strong>
  <p>{confirmation.objective}</p>
  {fields.map(field=><label className="field-label" key={field.key}>
   {field.label}
   {field.kind==='text'?
    <input required maxLength={200} value={values[field.key]||''} onChange={e=>setValues(v=>({...v,[field.key]:e.target.value}))}/>:
    <select required value={values[field.key]||''} onChange={e=>setValues(v=>({...v,[field.key]:e.target.value}))}>
     <option value="">请选择</option>
     {field.options.map(option=><option value={option.value} key={option.value}>{option.label}</option>)}
    </select>}
   {field.suggested&&<small>建议 · {field.options.find(option=>option.value===field.suggested)?.label||field.suggested}</small>}
  </label>)}
  <div className="result-actions">
   <button type="submit" className="primary" disabled={busy||fields.some(field=>!values[field.key]?.trim())}>确认并继续</button>
   <button type="button" disabled={busy} onClick={onCancel}>取消任务</button>
  </div>
 </form>;
}

export function RunDeliverables({delivery,passed,layers=[],download,onLayer,onPreviewMap,onReferenceMap,busy}){
 const items=delivery.files||[];
 const maps=items.filter(item=>item.role==='map');
 const bundles=items.filter(item=>item.role==='map_bundle');
 const grouped=new Map();
 for(const item of maps){
  const key=item.batch_id||item.id;
  if(!grouped.has(key)||item.format==='pdf')grouped.set(key,item);
 }
 const displayed=[...grouped.values()];
 const files=items.filter(item=>item.role!=='project'&&item.role!=='map_bundle'&&
   (item.role!=='map'||!displayed.includes(item)));
 const layer=layers.find(layer=>layer.id===delivery.layer_id);
 if(!maps.length&&!files.length&&!layer)return null;
 return <section className="run-deliverables" aria-label="本次成果">
  <header><Layers size={14}/><strong>{passed?'本次成果':'本次产物 · 待核验'}</strong></header>
  {layer&&onLayer&&<button className="result-layer" onClick={()=>onLayer(layer.id)}>
   <LocateFixed size={15}/><span>{layer.name}</span><small>{layer.count.toLocaleString()} {layer.kind==='raster'?'像元':'要素'}</small>
  </button>}
  {displayed.map(item=>{const bundle=bundles.find(file=>file.batch_id===item.batch_id);return <div className="result-map" key={item.id}>
   <button className="result-map-preview" onClick={()=>onPreviewMap?.(item)} aria-label={'预览 '+item.name}>
    <img src={item.preview_url} alt="地图成果缩略图" loading="lazy"/>
    <span><strong>{item.name}</strong><small>{bundle?`${maps.filter(file=>file.batch_id===item.batch_id).length} 种格式`:formatLabel(item.format)} · 成品预览</small></span>
   </button>
   <div className="result-actions">
    <button onClick={()=>download(item.url,item.name)}><ArrowDownToLine size={14}/>下载</button>
    {bundle&&<button onClick={()=>download(bundle.url,bundle.name)}><ArrowDownToLine size={14}/>全部格式</button>}
    {onReferenceMap&&<button disabled={busy} onClick={()=>onReferenceMap(item)}><MessageSquare size={14}/>继续改图</button>}
   </div>
  </div>})}
  {files.length>0&&<details className="result-files" open={maps.length===0||undefined}>
   <summary>数据与其他文件 · {files.length}</summary>
   {files.map(item=><button key={item.id} className="result-layer" onClick={()=>download(item.url,item.name)}>
    <ArrowDownToLine size={14}/><span>{item.name}</span><small>{formatLabel(item.format)}</small>
   </button>)}
  </details>}
 </section>;
}

export function MapArtifactPreview({item,project,close,download,onEdit,onVariant,notice}){
 const [audit,setAudit]=useState(null),[saving,setSaving]=useState(false),[error,setError]=useState('');
 useEffect(()=>{
  let disposed=false;setAudit(null);setError('');
  api('/map-reviews/'+item.map_review_id).then(data=>{if(!disposed)setAudit(data)}).catch(e=>{if(!disposed)setError(e.message)});
  return ()=>{disposed=true};
 },[item.id,item.map_review_id]);
 const findings=(audit?.report.checks||[]).filter(check=>check.status!=='pass');
 async function saveVariant(){
  setSaving(true);setError('');
  try{
   const result=await post('/layout/export',{base_export_id:item.id,format:'pdf',changes:{output_profile:'slides'}});
   await onVariant(result);
   notice('已另存 16:9 汇报版。');
  }catch(e){setError(e.message)}
  finally{setSaving(false)}
 }
 return <Modal title="地图成果" wide close={close}>
  <div className="map-artifact">
   <div className="artifact-sheet">
    <img src={item.preview_url} alt={item.name}/>
   </div>
   <div className="artifact-inspection">
    <strong>{item.name}</strong>
    <small>{audit?.report.preview_source==='artifact'?'预览来自交付文件':'版式预览'}</small>
    <div className="result-actions">
     <button className="primary" onClick={()=>download(item.url,item.name)}><ArrowDownToLine size={14}/>下载 {formatLabel(item.format)}</button>
     <button onClick={()=>onEdit(item)}><PenLine size={14}/>编辑布局</button>
     {project&&<button onClick={()=>download(project.url,project.name)}><FileImage size={14}/>可编辑工程包</button>}
     {audit?.layout.output_profile!=='slides'&&<button disabled={saving} onClick={saveVariant}>{saving&&<LoaderCircle className="spin" size={14}/>}另存 16:9 版</button>}
    </div>
    {error&&<p className="error-text" role="alert">{error}</p>}
    {audit&&<div className="artifact-findings">
     <strong><ShieldCheck size={14}/>成品检查</strong>
     {findings.length===0?<p>已覆盖的程序检查通过。</p>:findings.slice(0,16).map((check,i)=>{
      const element=check.evidence?.element;
      return element?<button key={i} onClick={()=>onEdit(item,element)}>{check.message}</button>:<p key={i}>{check.message}</p>;
     })}
    </div>}
   </div>
  </div>
 </Modal>;
}
