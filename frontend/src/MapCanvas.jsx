import React,{useEffect,useRef,useState} from 'react';
import * as maplibregl from 'maplibre-gl';
import 'maplibre-gl/dist/maplibre-gl.css';
import CompatibleMap from './CompatibleMap';
import {fieldColors,noValueColor} from './mapSymbols';
import mapWorkerURL from 'maplibre-gl/dist/maplibre-gl-worker.mjs?url';
maplibregl.setWorkerUrl(new URL(mapWorkerURL,window.location.href).href);
export default function MapCanvas({layers,selected,onSelect,fitRef,basemap,background,onReady,onError,onMove,onView}){
 const [failure,setFailure]=useState('');
 const node=useRef(),map=useRef(),cache=useRef(new Map()),rasterColors=useRef(new Map()),markers=useRef([]),select=useRef(onSelect),first=useRef(true),loaded=useRef(false);select.current=onSelect;
 useEffect(()=>{if(failure||!node.current)return;let m;try{m=new maplibregl.Map({container:node.current,style:{version:8,sources:{},layers:[{id:'background',type:'background',paint:{'background-color':'#e5edf3'}}]},center:[116.39,39.917],zoom:12.7,attributionControl:true});map.current=m;m.addControl(new maplibregl.NavigationControl(),'top-right');m.addControl(new maplibregl.ScaleControl({maxWidth:110}),'bottom-left');m.on('load',()=>{loaded.current=true;onReady(true)});m.on('idle',()=>{if(node.current&&m.getStyle().layers.length>1)node.current.dataset.ready='true'});m.on('error',e=>{const message=e.error?.message||'地图渲染失败';if(/worker.*(failed|error)|failed.*worker|webgl.*(unavailable|not supported)|context.*lost/i.test(message)){setFailure(message);return}if(e.error?.name!=='AbortError'&&!/signal is aborted/i.test(message))onError(message)});m.on('mousemove',e=>onMove([e.lngLat.lng,e.lngLat.lat]));m.on('moveend',()=>{const b=m.getBounds();onView?.({bounds:[b.getWest(),b.getSouth(),b.getEast(),b.getNorth()],zoom:m.getZoom(),center:[m.getCenter().lng,m.getCenter().lat]})});m.on('click',e=>{const f=m.queryRenderedFeatures(e.point).find(x=>x.source?.startsWith('geo-'));if(f)select.current(f.source.slice(4))});fitRef.current=b=>{const x=b?.bounds||b;if(x?.length===4&&x.every(Number.isFinite))m.fitBounds([[x[0],x[1]],[x[2],x[3]]],{padding:65,maxZoom:16,duration:550})};}catch(e){map.current=null;setFailure(e.message)}const o=new ResizeObserver(()=>m?.resize());o.observe(node.current);return()=>{o.disconnect();m?.remove();map.current=null;loaded.current=false};},[failure]);
 useEffect(()=>{
  const m=map.current;if(!m)return;
  const request=new AbortController();
  const ids=new Set(layers.map(layer=>layer.id));
  async function sync(){
   if(request.signal.aborted)return;
   for(const id of Object.keys(m.getStyle().sources)){
    if(!id.startsWith('geo-')||ids.has(id.slice(4)))continue;
    for(const part of ['-fill','-line','-point','-raster']){
     if(m.getLayer(id+part))m.removeLayer(id+part);
    }
    m.removeSource(id);
    cache.current.delete(id.slice(4));rasterColors.current.delete(id.slice(4));
   }
   markers.current.forEach(marker=>marker.remove());markers.current=[];
   for(const layer of layers){
    if(layer.kind==='raster'||cache.current.has(layer.id))continue;
    const response=await fetch(`/api/layers/${layer.id}/data`,{signal:request.signal});
    if(!response.ok)throw new Error('图层加载失败：'+layer.name);
    const data=await response.json();
    if(request.signal.aborted)return;
    cache.current.set(layer.id,data);
   }
   if(request.signal.aborted)return;
 for(const l of layers){const id='geo-'+l.id,visible=l.style.visible!==false,color=l.style.color||'#3d86b7';if(l.kind==='raster'){if(!m.getSource(id)){const b=l.bounds;m.addSource(id,{type:'image',url:`/api/layers/${l.id}/preview`,coordinates:[[b[0],b[3]],[b[2],b[3]],[b[2],b[1]],[b[0],b[1]]]});m.addLayer({id:id+'-raster',type:'raster',source:id,paint:{'raster-opacity':l.style.opacity??.85}});rasterColors.current.set(l.id,color)}m.setLayoutProperty(id+'-raster','visibility',visible?'visible':'none');m.setPaintProperty(id+'-raster','raster-opacity',l.style.opacity??.85);if(rasterColors.current.get(l.id)!==color){rasterColors.current.set(l.id,color);m.getSource(id).updateImage({url:`/api/layers/${l.id}/preview?color=${color.slice(1)}`})}continue}
 const data=cache.current.get(l.id);if(!m.getSource(id)){m.addSource(id,{type:'geojson',data});m.addLayer({id:id+'-fill',type:'fill',source:id,filter:['==',['geometry-type'],'Polygon'],paint:{'fill-color':color,'fill-opacity':.25}});m.addLayer({id:id+'-line',type:'line',source:id,filter:['any',['==',['geometry-type'],'LineString'],['==',['geometry-type'],'Polygon']],paint:{'line-color':color,'line-width':1.5}});m.addLayer({id:id+'-point',type:'circle',source:id,filter:['==',['geometry-type'],'Point'],paint:{'circle-color':color,'circle-radius':5,'circle-stroke-color':'white','circle-stroke-width':1.3}})}
 const field=l.style.field,symbols=fieldColors(l,data.features);
 let paint=color;
 if(symbols?.categories?.size){
  paint=['match',['to-string',['get',field]],...[...symbols.categories].flat(),noValueColor];
 }else if(symbols&&symbols.min<symbols.max){
  paint=['interpolate',['linear'],['coalesce',['get',field],symbols.min],symbols.min,'#d6e7f2',symbols.max,color];
 }
 m.setPaintProperty(id+'-fill','fill-color',paint);m.setPaintProperty(id+'-fill','fill-opacity',l.style.opacity??.25);m.setPaintProperty(id+'-line','line-color',paint);m.setPaintProperty(id+'-line','line-width',selected===l.id?2.2:1.1);m.setPaintProperty(id+'-point','circle-color',paint);m.setPaintProperty(id+'-point','circle-radius',l.name.includes('站')?7:4.5);m.setPaintProperty(id+'-point','circle-opacity',l.style.opacity??1);m.setPaintProperty(id+'-line','line-opacity',l.style.opacity??1);for(const x of ['-fill','-line','-point'])m.setLayoutProperty(id+x,'visibility',visible?'visible':'none');
 if(visible&&l.geometry_types[0]==='Point'&&(l.style.labels??l.name.includes('站'))&&data.features.length<=100){for(const f of data.features){const el=document.createElement('div');el.className='map-label';el.style.zIndex=String(layers.length-layers.indexOf(l));el.textContent=f.properties.name||f.properties['名称']||'';markers.current.push(new maplibregl.Marker({element:el,anchor:'bottom',offset:[0,-12]}).setLngLat(f.geometry.coordinates).addTo(m))}}
 }
 // The list is top-first; MapLibre paints later layers above earlier layers.
 for(const l of [...layers].reverse())for(const part of (l.kind==='raster'?['-raster']:['-fill','-line','-point']))m.moveLayer('geo-'+l.id+part);
 if(first.current&&layers.length){first.current=false;const focus=layers.find(x=>x.id===selected)||layers.find(x=>x.kind==='raster')||layers.at(-1);const bs=[focus.bounds];fitRef.current?.([Math.min(...bs.map(b=>b[0])),Math.min(...bs.map(b=>b[1])),Math.max(...bs.map(b=>b[2])),Math.max(...bs.map(b=>b[3]))])}
 }
  const apply=()=>sync().catch(error=>{if(!request.signal.aborted)onError(error.message)});
  if(loaded.current||m.isStyleLoaded())apply();else m.once('load',apply);
  return()=>{request.abort();m.off('load',apply)};
 },[layers,selected,failure]);
 useEffect(()=>{const m=map.current;if(!m)return;function apply(){if(!m.getSource('osm')){m.addSource('osm',{type:'raster',tiles:['https://tile.openstreetmap.org/{z}/{x}/{y}.png'],tileSize:256,attribution:'© OpenStreetMap contributors'});m.addLayer({id:'osm',type:'raster',source:'osm',paint:{'raster-saturation':-.75,'raster-opacity':.7}},m.getStyle().layers[1]?.id)}m.setLayoutProperty('osm','visibility',basemap?'visible':'none')}if(m.isStyleLoaded())apply();else m.once('load',apply)},[basemap]);
 useEffect(()=>{const m=map.current;if(!m)return;const apply=()=>m.setPaintProperty('background','background-color',background||'#e8ecee');if(m.isStyleLoaded())apply();else m.once('load',apply)},[background]);
 if(failure)return <CompatibleMap {...{layers,selected,onSelect,fitRef,basemap,background,onReady,onError,onMove,onView}}/>;
 return <div ref={node} className="map-canvas" data-renderer="maplibre" aria-label="交互地图"/>;
}
