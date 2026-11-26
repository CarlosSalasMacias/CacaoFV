const $=id=>document.getElementById(id);
let worker, result, zip, view='doctoral', busy=false;
const nombres={bf_usd:'Beneficio familiar SAF (BF)',cfp_usd:'Flujo de caja SAF + pago adicional',ac_usd:'Autoconsumo valorado',nip_usd:'Ingreso con trabajo familiar valorado',bf_persona_usd:'BF por persona',bf_ha_usd:'BF por hectárea SAF',bf_jornal_usd:'BF por jornada familiar',pm_pct:'Participación monetaria SAF',cc_usd:'Gastos operativos',economica:'Económica',ecologica:'Ecológica',social:'Social',IS:'Índice de sostenibilidad',social_comun:'Social común (sensibilidad)',IS_comun:'IS común (sensibilidad)',cert_estable:'Certificación estable C1',const:'Constante',ln_area:'Logaritmo de área SAF',n_hogar:'Miembros del hogar'};
const escape=s=>String(s??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
Object.assign(nombres,{alim_reduc_si:'Reducción de alimentación',salud_acceso:'Acceso a salud',escuela_asist:'Asistencia escolar',transp_dific:'Dificultad de transporte',decision_part:'Participación en decisiones',satisf_saf:'Satisfacción con el SAF',registro_econ:'Registro económico',apoyo_aplicado:'Apoyo técnico aplicado'});
const fmt=(v,k)=>v===''||v===null||v===undefined?'—':typeof v==='boolean'?(v?'Sí':'No'):typeof v==='number'?((k==='p'||k==='p_holm')&&v<.0001?'&lt;0,0001':new Intl.NumberFormat('es-EC',{maximumFractionDigits:k==='p'||k==='p_holm'?4:2}).format(v)):escape(nombres[v]||v);
function tabla(rows,cols){if(!rows?.length)return '<p class="table-empty">Sin resultados estimables para esta base o diseño.</p>';return '<div class="table-scroll"><table><thead><tr>'+cols.map(([k,t])=>'<th scope="col">'+escape(t)+'</th>').join('')+'</tr></thead><tbody>'+rows.map(r=>'<tr>'+cols.map(([k])=>'<td'+(typeof r[k]==='number'?' class="number"':'')+'>'+fmt(r[k],k)+'</td>').join('')+'</tr>').join('')+'</tbody></table></div>';}
function seccion(t,sub,rows,cols){return '<section class="panel-card"><h3>'+t+'</h3><p>'+sub+'</p>'+tabla(rows,cols)+'</section>';}
function render(){
  if(!result)return;
  renderGrafica();
  $('redaccion').hidden=!result.documentos?.[view];
  if(view==='doctoral'||view==='pregrado'){
    $('redaccion-titulo').textContent=view==='doctoral'?'Documentos del doctorado':'Documentos del pregrado';
  }
  document.querySelectorAll('[data-view]').forEach(b=>b.classList.toggle('active',b.dataset.view===view));
  if(view==='doctoral')$('panel').innerHTML=seccion('Aporte económico de los sistemas','Diferencia C1 − C0. El BF es el resultado primario, en USD/hogar/año. Los indicadores secundarios incluyen ajuste de Holm.',result.economicos,[['variable','Indicador'],['n_C0','n C0'],['n_C1','n C1'],['media_C0','Media C0'],['media_C1','Media C1'],['diferencia_C1_C0','Diferencia'],['ic95_inf','IC95% inf.'],['ic95_sup','IC95% sup.'],['p','p'],['p_holm','p Holm'],['unidad','Unidad'],['estado','Estado']])+seccion('Bienestar social y gestión','Pruebas categóricas u ordinales, según el indicador. Revise denominadores y faltantes en el informe descargable.',result.sociales,[['variable','Variable'],['n_C0','n C0'],['n_C1','n C1'],['prueba','Prueba'],['p','p'],['p_holm','p Holm'],['diferencia_pp','Diferencia pp'],['theta_C1_C0','Probabilidad de superioridad']])+seccion('Asociación ajustada · errores HC3','Ajuste por superficie actual y miembros del hogar. No identifica un efecto causal de la certificación.',result.modelo,[['termino','Término'],['coeficiente','Coeficiente'],['error_HC3','Error HC3'],['ic95_inf','IC95% inf.'],['ic95_sup','IC95% sup.'],['p','p']])+seccion('Viabilidad del modelo','Los umbrales operativos no garantizan potencia estadística.',result.modelo_info,[['n','n'],['estado','Estado'],['nota','Observación']]);
  if(view==='pregrado')$('panel').innerHTML=seccion('Tres dimensiones de sostenibilidad','Valores relativos entre 0 y 1; cada dimensión aporta un tercio del índice global. La certificación no otorga puntos.',result.sostenibilidad,[['grupo','Grupo'],['indice','Dimensión / índice'],['n','n válido'],['no_calculable','No calculable'],['media','Media'],['mediana','Mediana'],['de','Desv. estándar']])+seccion('Límites de relativización','Límites comunes a todos los hogares elegibles del archivo (método principal y recortes). No compare archivos distintos sin conservar la misma referencia.',result.relativizacion,[['indicador','Indicador'],['metodo','Método'],['limite_inf','Límite inf.'],['limite_sup','Límite sup.'],['n_recortados_inf','Recortados inf.'],['n_recortados_sup','Recortados sup.'],['activo','Activo'],['motivo','Motivo']])+seccion('Sensibilidad a la relativización','Variantes de relativización: diferencia media del IS C1 − C0 (descriptiva, sin valor p) y concordancia con el método principal.',result.sensibilidad_relativizacion,[['variante','Variante'],['n_IS','n con IS'],['diferencia_media_IS_C1_C0','Diferencia media IS C1−C0'],['rho_spearman_IS_vs_principal','rho de Spearman vs principal'],['n_hogares_cambian_clase','Hogares que cambian de clase']])+'<div class="callout">NS y NR cuentan como faltantes. Solo un NA estructural reduce el número de indicadores aplicables. Una dimensión requiere al menos 80% de cobertura; la social exige además cuatro indicadores válidos.</div>';
  if(view==='calidad')$('panel').innerHTML=seccion('Composición de la base','C0: sin certificación anual; C1: estable y total; C2: cobertura parcial; C3: transición; CU: información insuficiente. C2, C3 y CU se describen por separado.',Object.entries(result.grupos).map(([grupo,n])=>({grupo,n})),[['grupo','Grupo'],['n','Hogares']])+seccion('Avisos para revisar','Los errores que impiden el análisis detienen la carga. Estos avisos conservan la incertidumbre, sin corregir respuestas automáticamente.',result.avisos,[['id_hogar','Hogar'],['campo','Campo'],['mensaje','Aviso']])+seccion('Cobertura de indicadores','Revise dónde se pierden observaciones antes de interpretar diferencias.',result.cobertura,[['grupo','Grupo'],['indicador','Indicador'],['n_total','Total'],['n_valido','Válidos'],['n_NA','No aplica'],['n_otros_faltantes','Otros faltantes']])+'<div class="callout">'+(result.etapa==='SIMULACION'?'La base ficticia permite probar el cálculo de pruebas e intervalos.':'Esta ejecución resume los hogares de la base. El Excel de Kobo registra respuestas, mientras que el procedimiento de selección debe documentarse en la tesis.')+'</div>';
}
function renderGrafica(){
  const graficas=result.graficas?.[view]??[];
  const selector=$('seleccionar-grafica');
  const seleccionAnterior=selector.value;
  selector.innerHTML=graficas.map(g=>'<option value="'+escape(g.nombre)+'">'+escape(g.titulo)+'</option>').join('');
  if(graficas.some(g=>g.nombre===seleccionAnterior))selector.value=seleccionAnterior;
  $('selector-grafica').hidden=graficas.length<2;
  const grafica=graficaSeleccionada();
  $('graficas').hidden=view==='calidad';
  $('grafica-contenido').hidden=!grafica;
  $('grafica-vacia').hidden=Boolean(grafica);
  const imagen=$('grafica-imagen');
  if(grafica){
    imagen.alt=grafica.alt;
    imagen.src='data:image/png;base64,'+grafica.png;
  }else{
    imagen.removeAttribute('src');
    imagen.alt='';
  }
}
function graficaSeleccionada(){
  const graficas=result?.graficas?.[view]??[];
  return graficas.find(g=>g.nombre===$('seleccionar-grafica').value)??graficas[0];
}
function status(message,error=false){$('status').hidden=false;$('status').classList.toggle('error',error);$('status').textContent=message;}
function controls(){ $('demo').disabled=busy;$('archivo').disabled=busy; }
function clearResult(){
  result=null;
  zip=null;
  $('grafica-imagen').removeAttribute('src');
  $('output').hidden=true;
  $('empty').hidden=false;
}
function start(buffer,name,demo){
  clearResult();busy=true;controls();
  if(!worker){worker=new Worker('worker.js?v=0.6.0');worker.onmessage=({data})=>{
    if(data.type==='progress')status(data.message);
    if(data.type==='error'){busy=false;controls();const lines=data.message.split('\n').filter(Boolean);status('No se pudo analizar. '+(lines.findLast(s=>s.includes('ErrorDatos:'))||lines.at(-1)||data.message),true);}
    if(data.type==='result'){busy=false;controls();result=data.result;zip=data.zip;$('status').hidden=true;$('empty').hidden=true;$('output').hidden=false;
      $('badge').textContent=result.etapa==='SIMULACION'?'SIMULACIÓN FICTICIA · Solo para probar la aplicación; no es evidencia sobre productores.':result.etapa==='PILOTO'?'PILOTO · Resultados descriptivos para validar el instrumento.':'DATOS DE CAMPO · Revise el diseño y la cobertura antes de interpretar.';
      const b=result.economicos.find(r=>r.variable==='bf_usd');
      $('metrics').innerHTML=[['HOGARES ANALIZADOS',result.n_analizados,'Elegibles con consentimiento'],['BF CON DATOS',Number(b?.n_C0||0)+Number(b?.n_C1||0),'Comparación principal C0 + C1'],['GRUPOS C0 / C1',(result.grupos.C0||0)+' / '+(result.grupos.C1||0),'Otros grupos se describen aparte']].map(([l,v,s])=>'<div class="metric"><span>'+l+'</span><strong>'+escape(v)+'</strong><small>'+s+'</small></div>').join('');render();
    }
  };worker.onerror=()=>{busy=false;controls();status('El motor no pudo iniciarse. Revise la conexión y vuelva a intentarlo.',true);worker.terminate();worker=null;};}
  status('Preparando el análisis…');worker.postMessage({buffer,name,demo},[buffer]);
}
$('archivo').onchange=async()=>{
  const archivo=$('archivo').files[0];
  if(!archivo||busy)return;
  // Permite volver a seleccionar el mismo archivo si la lectura falla.
  $('archivo').value='';
  if(!archivo.name.toLowerCase().endsWith('.xlsx')||archivo.size>20*1024*1024){
    status('Seleccione un archivo .xlsx de hasta 20 MB.',true);
    return;
  }
  clearResult();
  $('filename').textContent=archivo.name;
  busy=true;
  controls();
  status('Leyendo el Excel de Kobo…');
  try{
    start(await archivo.arrayBuffer(),archivo.name,false);
  }catch{
    busy=false;
    controls();
    status('No se pudo leer el archivo. Vuelva a seleccionarlo.',true);
  }
};
$('demo').onclick=async()=>{try{busy=true;controls();const r=await fetch('demo/base_ficticia.json');if(!r.ok)throw Error();start(await r.arrayBuffer(),'base_ficticia.json',true);}catch{busy=false;controls();status('No se pudo cargar la demostración. Revise su conexión.',true);}};
document.querySelectorAll('[data-view]').forEach(b=>b.onclick=()=>{view=b.dataset.view;render();});
function descargar(contenido, tipo, nombre){
  const url=URL.createObjectURL(new Blob([contenido],{type:tipo}));
  const enlace=document.createElement('a');
  enlace.href=url;
  enlace.download=nombre;
  enlace.click();
  setTimeout(()=>URL.revokeObjectURL(url),1000);
}
function descargarBorrador(apartado){
  const borrador=result?.documentos?.[view]?.[apartado];
  if(borrador)descargar(borrador,'text/markdown;charset=utf-8',`CacaoFV_${result.etapa}_${view}_${apartado}.md`);
}
$('metodologia').onclick=()=>descargarBorrador('metodologia');
$('resultados-discusion').onclick=()=>descargarBorrador('resultados_discusion');
function descargarGrafica(formato){
  const grafica=graficaSeleccionada();
  if(!grafica)return;
  const contenido=formato==='png'
    ? Uint8Array.from(atob(grafica.png),c=>c.charCodeAt(0))
    : grafica.svg;
  const tipo=formato==='png'?'image/png':'image/svg+xml';
  descargar(contenido,tipo,`CacaoFV_${result.etapa}_${grafica.nombre}.${formato}`);
}
$('seleccionar-grafica').onchange=renderGrafica;
$('grafica-png').onclick=()=>descargarGrafica('png');
$('grafica-svg').onclick=()=>descargarGrafica('svg');
$('download').onclick=()=>descargar(zip,'application/zip',`CacaoFV_${result.etapa}_resultados.zip`);
$('reset').onclick=()=>{worker?.terminate();worker=null;$('archivo').value='';$('filename').textContent='Un archivo .xlsx · hasta 20 MB';clearResult();$('status').hidden=true;controls();};
