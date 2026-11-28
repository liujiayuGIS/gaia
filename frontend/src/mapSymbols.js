const palette=['#0b7c75','#c76743','#4675a7','#785623','#8559a6','#667f30',
 '#9c5261','#376477','#687884','#b58224','#5262a2','#475b45'];
export const noValueColor='#a4afb3';

export function fieldColors(layer,features){
 const field=layer.style.field;
 if(!field)return null;
 const values=features.map(feature=>feature.properties[field]).filter(value=>value!=null);
 if(!values.length)return null;
 if(layer.style.classification==='categorical'||values.some(value=>typeof value!=='number')){
  const categories=[...new Set(values.map(String))].sort().slice(0,palette.length);
  return {categories:new Map(categories.map((key,index)=>[key,palette[index]]))};
 }
 let min=Infinity,max=-Infinity;
 for(const value of values){min=Math.min(min,value);max=Math.max(max,value)}
 return {min,max};
}
