"""Adaptador Kobo → tablas del protocolo. Se ejecuta en memoria local del navegador."""
from pathlib import Path
import json, re, hashlib, zipfile, io, shutil
import pandas as pd
from esquema import CODIGOS, CAMPOS, CERT_COLS, VENTAS_COLS, ESTADOS_COLS, VERSION
from comun import ErrorDatos

PERIODO = ('2025-11-01', '2026-10-31')

def texto(v):
    if v is None or pd.isna(v): return ''
    if isinstance(v, float) and v.is_integer(): return str(int(v))
    return str(v).strip()

def columnas(tabla):
    """Reconoce rutas de grupos sin aceptar dos columnas con el mismo nombre final.

    Kobo expande cada pregunta de selección múltiple en columnas «pregunta/opción»
    (p. ej. beneficios_priorizados/NS y dificultades_priorizadas/NS). Esas columnas
    de opción no se usan (el formulario calcula benef_* y dific_*) y se descartan
    antes de comprobar ambigüedades, para que dos opciones homónimas no bloqueen la carga."""
    partes = [re.split(r'[/\\]', str(c)) for c in tabla.columns]
    finales = {p[-1] for p in partes}
    conservar = [len(p) < 2 or p[-2] not in finales for p in partes]
    t = tabla.loc[:, conservar].copy()
    nombres = [p[-1] for p, ok in zip(partes, conservar) if ok]
    if len(nombres) != len(set(nombres)):
        raise ErrorDatos('Hay columnas ambiguas con el mismo nombre final. Exporte nombres XML, sin etiquetas.')
    t.columns = nombres
    return t.fillna('').map(texto)

def fecha(v):
    return texto(v)[:10]

def validar_exportacion(hojas):
    """Mensajes específicos para exportaciones vacías o con encabezados de etiquetas."""
    if all(t.empty for t in hojas.values()):
        raise ErrorDatos('La exportación no contiene entrevistas. Kobo genera un archivo vacío cuando el formulario aún no tiene envíos.')
    finales = [re.split(r'[/\\]', str(c))[-1] for t in hojas.values() for c in t.columns]
    if 'id_hogar' not in finales and any(' ' in c.strip() or '?' in c for c in finales):
        raise ErrorDatos("Los encabezados parecen textos de preguntas. Exporte con 'Valores y encabezados XML' en lugar de 'Etiquetas'.")

def adaptar_kobo(hojas):
    validar_exportacion(hojas)
    hojas = {n: columnas(t) for n,t in hojas.items()}
    nombres_principales = [n for n,t in hojas.items() if 'id_hogar' in t and 'consiente' in t]
    if len(nombres_principales) != 1:
        raise ErrorDatos('No se reconoce una única hoja principal. Descargue XLSX de Kobo con nombres y valores XML, e incluya todas las hojas.')
    nombre_principal = nombres_principales[0]
    principal = hojas[nombre_principal]
    if principal.empty: raise ErrorDatos('El archivo no contiene entrevistas.')
    for c in ['grupo_cert','tipo_levantamiento','periodo_inicio','periodo_fin','vc_usd','cc_ins_usd','salud_acceso_estado']:
        if c not in principal: raise ErrorDatos(f'Falta {c}. Revise la versión del formulario y la exportación XML.')
    etapas = set(principal.tipo_levantamiento) - {''}
    avisos = []
    if '' not in set(principal.tipo_levantamiento) and len(etapas)==2 and 'SIMULACION' in etapas:
        # Simulaciones de prueba mezcladas con una sola etapa real: se descartan las simulaciones y sus repeticiones.
        sim = principal.tipo_levantamiento.eq('SIMULACION')
        idx_sim = set(principal.loc[sim,'_index']) - {''} if '_index' in principal else set()
        for id in principal.loc[sim,'id_hogar']:
            avisos.append(dict(id_hogar=id,campo='tipo_levantamiento',mensaje='Hogar de SIMULACION descartado: el archivo contiene también datos reales.'))
        principal = principal.loc[~sim].copy(); hojas[nombre_principal] = principal
        for n,t in hojas.items():
            if n!=nombre_principal and '_parent_index' in t: hojas[n] = t.loc[~t._parent_index.isin(idx_sim)].copy()
        etapas = set(principal.tipo_levantamiento) - {''}
    if len(etapas)!=1 or '' in set(principal.tipo_levantamiento):
        raise ErrorDatos('El archivo mezcla etapas o tiene etapas vacías. Exporte SIMULACION, PILOTO o CAMPO por separado.')
    etapa = next(iter(etapas))
    if etapa not in ('SIMULACION','PILOTO','CAMPO'): raise ErrorDatos('Tipo de levantamiento desconocido.')
    for c,esperado in zip(['periodo_inicio','periodo_fin'],PERIODO):
        if set(principal[c].map(fecha)) != {esperado}:
            raise ErrorDatos(f'{c}: se requiere el periodo común {PERIODO[0]} a {PERIODO[1]}. No mezcle periodos.')
    if etapa=='SIMULACION' and not principal.id_hogar.str.startswith('SIM_').all():
        raise ErrorDatos('En simulaciones Kobo todos los códigos deben comenzar por SIM_.')
    if etapa!='SIMULACION' and principal.id_hogar.str.startswith('SIM').any():
        raise ErrorDatos('Hay códigos de simulación mezclados con datos reales.')
    indices = principal.get('_index', pd.Series('',index=principal.index))
    if indices.ne('').any() and (indices.eq('').any() or indices.duplicated().any()):
        raise ErrorDatos('_index vacío o duplicado: no es posible vincular las hojas repetidas.')
    padres = dict(zip(indices,principal.id_hogar))
    hogares=[]; estados=[]; certs=[]; ventas=[]; c1_ok=set(); c1_parcial=[]
    for _,r in principal.iterrows():
        h={c:texto(r.get(c,'')) for c in CODIGOS}
        # El servidor identifica la cuenta que envió; no se usa para identificar al productor.
        h['encuestador']=texto(r.get('_submitted_by','')) or h['encuestador']
        if not h['fecha']:
            # Sin fecha capturada: usar la primera marca de tiempo del formulario (AAAA-MM-DD).
            h['fecha']=next((fecha(r.get(k,'')) for k in ('today','start','_submission_time') if texto(r.get(k,''))),'')
        for c in CODIGOS:
            raw=texto(r.get(c+'_respuesta',h[c])); estado=texto(r.get(c+'_estado',''))
            if raw in ('NS','NR','NA'):
                h[c]=''; estado=raw
            if estado in ('NS','NR','NA'): h[c]=''
            if estado: estados.append(dict(id_hogar=h['id_hogar'],campo=c,estado=estado,fuente='KOBO',nota=''))
        # Kobo deja vacíos los cálculos *_estado de preguntas no relevantes. Esos vacíos
        # son NA estructurales (la pregunta no aplicaba), no faltantes sin motivo.
        registrados={e['campo'] for e in estados if e['id_hogar']==h['id_hogar']}
        for c,aplica in [('pago_incluido_usd',h['pago_inclusion']=='PARCIAL'),
                         ('conv_bosque_ha',h['conv_bosque']!='0'),
                         ('n_aplic_plag',h['plag_sint']!='0')]:
            if h[c]=='' and not aplica and c not in registrados:
                estados.append(dict(id_hogar=h['id_hogar'],campo=c,estado='NA',fuente='KOBO',nota='No aplicable según respuesta previa'))
        # El cálculo de duración del formulario usa el metadato «end», que Kobo fija al
        # finalizar y no siempre llega a duracion_min. Se reconstruye aquí: fin − inicio − pausas.
        if h['duracion_min']=='':
            ini,fin=texto(r.get('inicio_entrevista',r.get('start',''))),texto(r.get('fin_entrevista',r.get('end','')))
            if ini and fin:
                try:
                    minutos=(pd.Timestamp(fin)-pd.Timestamp(ini)).total_seconds()/60-float(texto(r.get('pausas_min','')) or 0)
                except (ValueError,TypeError):
                    minutos=None
                if minutos is not None and 0<=minutos<=240:
                    h['duracion_min']=f'{minutos:.1f}'
                else:
                    avisos.append(dict(id_hogar=h['id_hogar'],campo='duracion_min',mensaje='Duración no plausible (formulario reabierto o pausas mal registradas); queda sin calcular.'))
        if h['pago_inclusion']=='':
            # Mantener incertidumbre como faltante, sin imputar prima adicional.
            # La sensibilidad del motor también reconoce NR, NS y vacío.
            pass
        hogares.append(h)
        if texto(r.get('pm_cat_decl_respuesta',''))=='FUERA':
            h['pm_cat_decl']='FUERA'
            avisos.append(dict(id_hogar=h['id_hogar'],campo='pm_cat_decl',mensaje='FUERA: se conserva en el archivo original; no se convierte a porcentaje.'))
    def vincular(t,r):
        p=texto(r.get('_parent_index',''))
        if not p or p not in padres: raise ErrorDatos('Repetición sin _parent_index válido en la hoja principal.')
        return padres[p]
    for n,t in hojas.items():
        if 'esquema_nombre' in t:
            for _,r in t.iterrows():
                id=vincular(t,r); h=next(x for x in hogares if x['id_hogar']==id)
                anual=texto(r.get('cert_anual',r.get('cert_anual_respuesta','')))
                todo=texto(r.get('cert_todo',r.get('cert_todo_respuesta','')))
                inicio=fecha(r.get('cert_inicio_fecha','')); fin=fecha(r.get('cert_fin_fecha',''))
                anio=texto(r.get('cert_inicio_anio',''))
                if anual=='1' and anio and float(anio)>2025:
                    raise ErrorDatos(f'{id}: inicio de certificación posterior al inicio del periodo, pero declara cobertura anual.')
                if h['grupo_cert']=='C1':
                    if anual=='1' and todo=='1' and h['area_saf_ha']!='': c1_ok.add(id)
                    elif not (anual=='1' and todo=='1'): c1_parcial.append(id)
                nombre=texto(r.get('esquema_nombre',''))
                if not nombre: raise ErrorDatos(f'{id}: certificación sin nombre.')
                certs.append(dict(id_hogar=id,esquema_id=nombre,norma_alcance=texto(r.get('norma_alcance','')),
                    inicio=inicio,fin=fin,area_ha=h['area_saf_ha'] if todo=='1' else texto(r.get('cert_area_ha','')),
                    cubre_periodo_completo=anual if anual in ('0','1') else '',fuente=texto(r.get('cert_fuente',r.get('cert_fuente_respuesta','')))))
                if not inicio:
                    avisos.append(dict(id_hogar=id,campo='cert_inicio_fecha',mensaje='Sin fecha exacta: cobertura anual basada en declaración, no verificación documental. No se inventó una fecha.'))
        if 'venta_importe' in t:
            for j,(_,r) in enumerate(t.iterrows()):
                id=vincular(t,r)
                ventas.append(dict(id_hogar=id,operacion_id=str(j+1),presentacion=texto(r.get('venta_presentacion','')),
                    cantidad_original=texto(r.get('venta_cantidad','')),unidad_original=texto(r.get('venta_unidad','')),
                    kg_por_unidad='1' if texto(r.get('venta_unidad',''))=='KG' else texto(r.get('venta_kg_unidad','')),
                    importe_usd=texto(r.get('venta_importe','')),fuente='KOBO'))
    for h in hogares:
        if h['grupo_cert']=='C1' and h['id_hogar'] not in c1_ok and h['area_saf_ha']=='':
            raise ErrorDatos(f"{h['id_hogar']}: C1 requiere la superficie del SAF para comprobar cobertura total.")
        if h['grupo_cert']=='C1' and h['id_hogar'] not in c1_ok:
            raise ErrorDatos(f"{h['id_hogar']}: C1 requiere al menos un certificado con cobertura anual y total. Revise su clasificación.")
    for id in c1_parcial:
        if id in c1_ok:
            avisos.append(dict(id_hogar=id,campo='certificacion',mensaje='Certificado incorporado o parcial dentro del periodo; el hogar sigue en C1 porque otro esquema cubre todo el SAF el año completo'))
    for _,r in principal.iterrows():
        id=r.id_hogar
        n=texto(r.get('n_certificados',''))
        if n and float(n)!=sum(x['id_hogar']==id for x in certs):
            raise ErrorDatos(f'{id}: n_certificados no coincide con las filas repetidas. Incluya todas las hojas del Excel.')
        # El detalle de ventas solo sirve para contrastar vc_usd: si no cuadra con n_ventas
        # (p. ej. un envío editado en Kobo que conserva filas sobrantes), se descarta ese
        # detalle con aviso en lugar de bloquear todo el archivo.
        n=texto(r.get('n_ventas',''))
        filas=sum(x['id_hogar']==id for x in ventas)
        if n and float(n)!=filas:
            ventas=[x for x in ventas if x['id_hogar']!=id]
            avisos.append(dict(id_hogar=id,campo='n_ventas',mensaje=f'n_ventas={n} pero hay {filas} filas de ventas; se descartó el detalle de ventas de este hogar. Revise el envío en Kobo.'))
    meta=[dict(clave=k,valor=v) for k,v in dict(tipo_datos='SIMULACION' if etapa=='SIMULACION' else 'CAMPO',
        etapa=etapa,periodo_inicio=PERIODO[0],periodo_fin=PERIODO[1],diseno='NO_DEFINIDO',version_app=VERSION).items()]
    return dict(Hogares=hogares,Estados=estados,Certificaciones=certs,Ventas=ventas,Metadatos=meta),avisos

def ejecutar_archivo(contenido, nombre, diseno='NO_DEFINIDO', demo=False):
    """Devuelve tablas resumidas y un ZIP reproducible; no transmite datos."""
    import analisis_doctoral, analisis_pregrado
    raiz=Path('/trabajo') if Path('/home/pyodide').exists() else Path(__file__).parent.parent/'tests'/'_salida'
    if raiz.exists(): shutil.rmtree(raiz)
    entrada=raiz/'entrada'; entrada.mkdir(parents=True)
    avisos=[]
    if nombre.lower().endswith('.json'):
        if not demo: raise ErrorDatos('JSON solo se utiliza para la demostración interna. Para sus datos cargue XLSX de Kobo.')
        datos=json.loads(contenido)
        if not all(str(x.get('id_hogar','')).startswith('SIM') for x in datos['Hogares']):
            raise ErrorDatos('La demostración contiene identificadores no ficticios.')
    else:
        hojas=pd.read_excel(io.BytesIO(contenido),sheet_name=None,dtype=str,keep_default_na=False,engine='openpyxl')
        datos,avisos=adaptar_kobo(hojas)
    md={x['clave']:x['valor'] for x in datos['Metadatos']}
    etapa=md.get('etapa',md.get('tipo_datos'))
    if demo: diseno='aleatorio_simple_independiente'
    if etapa=='PILOTO': diseno='NO_DEFINIDO'
    md.update(diseno=diseno,version_app=VERSION,sha256_entrada=hashlib.sha256(contenido).hexdigest(),archivo=nombre)
    datos['Metadatos']=[dict(clave=k,valor=v) for k,v in md.items()]
    for n,cols in [('Hogares',CODIGOS),('Certificaciones',CERT_COLS),('Ventas',VENTAS_COLS),('Estados',ESTADOS_COLS),('Metadatos',['clave','valor'])]:
        pd.DataFrame(datos[n],columns=cols).to_csv(entrada/(n+'.csv'),index=False,encoding='utf-8-sig')
    # Trazabilidad de columnas originales (incluye estados de repeticiones); nunca se publica en GitHub.
    if not demo:
        for j,(n,t) in enumerate(hojas.items()):
            t.to_csv(raiz/f'original_hoja_{j+1}.csv',index=False,encoding='utf-8-sig')
        (raiz/'hojas_originales.json').write_text(json.dumps(list(hojas),ensure_ascii=False),encoding='utf-8')
    (raiz/'entrada_sha256.txt').write_text(md['sha256_entrada'],encoding='utf-8')
    pd.DataFrame(avisos,columns=['id_hogar','campo','mensaje']).to_csv(raiz/'avisos_importacion.csv',index=False,encoding='utf-8-sig')
    analisis_doctoral.ejecutar(entrada,raiz/'doctoral')
    analisis_pregrado.ejecutar(entrada,raiz/'pregrado')
    def leer(p):
        try: return pd.read_csv(raiz/p).fillna('').to_dict(orient='records')
        except pd.errors.EmptyDataError: return []
    grupos=pd.Series([x['grupo_cert'] for x in datos['Hogares'] if str(x['consiente'])=='1' and str(x['saf_confirmado'])=='1']).value_counts().to_dict()
    result=dict(etapa=etapa,diseno=diseno,grupos=grupos,version=VERSION,
        economicos=leer('doctoral/contrastes_economicos.csv'),sociales=leer('doctoral/contrastes_sociales.csv'),
        modelo=leer('doctoral/modelo_HC3.csv'),modelo_info=leer('doctoral/informacion_modelo.csv'),
        sostenibilidad=leer('pregrado/resumen_indices.csv'),relativizacion=leer('pregrado/parametros_relativizacion.csv'),
        cobertura=leer('pregrado/cobertura_indicadores.csv'),
        sensibilidad_relativizacion=leer('pregrado/sensibilidad_relativizacion_resumen.csv'),
        avisos=avisos+leer('doctoral/avisos_validacion.csv'),
        n_analizados=len(leer('doctoral/indicadores_hogares.csv')),
        informes={n:(raiz/n/'reporte.html').read_text(encoding='utf-8') for n in ('doctoral','pregrado')})
    from redaccion import generar_documentos
    from graficas import generar_graficas
    ejecucion=json.loads((raiz/'doctoral'/'ejecucion.json').read_text(encoding='utf-8'))
    result['documentos']=generar_documentos(result,md,ejecucion,leer('pregrado/comparaciones_indices.csv'),leer('pregrado/sensibilidad_relativizacion_resumen.csv'))
    result['graficas']=generar_graficas(raiz,etapa,leer('doctoral/resumen_por_grupo.csv'),result['sostenibilidad'],
                                        leer('pregrado/resumen_indicadores_normalizados.csv'))
    for tesis, apartados in result['documentos'].items():
        for apartado, contenido_md in apartados.items():
            (raiz/tesis/(apartado+'.md')).write_bytes(contenido_md.encode('utf-8'))
    buffer=io.BytesIO()
    with zipfile.ZipFile(buffer,'w',zipfile.ZIP_DEFLATED) as z:
        for p in sorted(raiz.rglob('*')):
            if p.is_file(): z.write(p,p.relative_to(raiz))
        for p in Path(__file__).parent.glob('*.py'): z.write(p,'codigo/'+p.name)
        z.write(Path(__file__).parent/'configuracion.json','codigo/configuracion.json')
    return json.dumps(result,ensure_ascii=False,allow_nan=False),buffer.getvalue()
