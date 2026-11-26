"""Pruebas reproducibles: python -m unittest discover -s tests -v (desde CacaoFV)."""
import sys, json, copy, unittest, io, zipfile
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'engine'))
import pandas as pd
import numpy as np
from unittest.mock import patch
from aplicacion import adaptar_kobo, columnas, ejecutar_archivo, PERIODO
from comun import ErrorDatos, derivar
from analisis_pregrado import normalizar
from esquema import VERSION

ROOT=Path(__file__).resolve().parents[1]

def fixture():
    origen=json.loads((ROOT/'demo'/'base_ficticia.json').read_text(encoding='utf-8'))
    ids={r['id_hogar']:'SIM_'+r['id_hogar'] for r in origen['Hogares']}
    principal=[];cert=[]
    for i,r in enumerate(origen['Hogares'],1):
        x=r.copy();x.update(id_hogar=ids[r['id_hogar']],_index=str(i),tipo_levantamiento='SIMULACION',periodo_inicio=PERIODO[0],periodo_fin=PERIODO[1])
        cs=[c for c in origen['Certificaciones'] if c['id_hogar']==r['id_hogar']]
        x['n_certificados']=str(len(cs));x['n_ventas']='0';x['salud_acceso_estado']='VALIDO'
        for e in origen['Estados']:
            if e['id_hogar']==r['id_hogar']: x[e['campo']+'_estado']=e['estado']
        principal.append(x)
        for c in cs:
            cert.append(dict(_parent_index=str(i),esquema_nombre=c['esquema_id'],norma_alcance=c['norma_alcance'],cert_anual=c['cubre_periodo_completo'],cert_todo='1' if float(c['area_ha'])>=float(r['area_saf_ha'])-1e-6 else '0',cert_area_ha=c['area_ha'],cert_inicio_fecha=c['inicio'],cert_fin_fecha=c['fin'],cert_fuente=c['fuente']))
    # Los estados de datos opcionales se representan exactamente según el origen.
    for r in principal:
        if not str(r.get('salud_acceso','')).strip(): r['salud_acceso_estado']=next((e['estado'] for e in origen['Estados'] if ids[e['id_hogar']]==r['id_hogar'] and e['campo']=='salud_acceso'),'NS')
    return {'encuesta':pd.DataFrame(principal).fillna('').map(str),'certificaciones':pd.DataFrame(cert).fillna('').map(str)}

class Motor(unittest.TestCase):
    def test_rutas(self):
        self.assertEqual(list(columnas(pd.DataFrame({'q1/id_hogar':['A']}))),['id_hogar'])
        with self.assertRaises(ErrorDatos): columnas(pd.DataFrame({'q1/id_hogar':['A'],'q2/id_hogar':['B']}))
    def test_opciones_seleccion_multiple_homonimas(self):
        # Exportación XML real: dos select_multiple comparten las opciones NS y NR.
        t=pd.DataFrame({'q15/beneficios_priorizados':['precio NS'],'q15/beneficios_priorizados/precio':['1'],
                        'q15/beneficios_priorizados/NS':['1'],'q15/dificultades_priorizadas':['NS'],
                        'q15/dificultades_priorizadas/NS':['1'],'benef_precio':['1']})
        self.assertEqual(sorted(columnas(t)),['benef_precio','beneficios_priorizados','dificultades_priorizadas'])
    def test_repeticiones_no_multiplican_hogares(self):
        d,_=adaptar_kobo(fixture());self.assertEqual(len(d['Hogares']),120);self.assertGreater(len(d['Certificaciones']),120)
    def test_margen_certificacion_sin_fecha_inventada(self):
        t=fixture();t['certificaciones']['cert_inicio_fecha']='';d,a=adaptar_kobo(t)
        self.assertTrue(all(x['inicio']=='' for x in d['Certificaciones']));self.assertTrue(a)
    def test_estados_y_cero(self):
        t=fixture();t['encuesta'].loc[0,'vc_usd']='0';t['encuesta'].loc[0,'vc_usd_estado']='VALIDO'
        t['encuesta'].loc[1,'salud_acceso']='';t['encuesta'].loc[1,'salud_acceso_respuesta']='NA'
        d,_=adaptar_kobo(t);self.assertEqual(d['Hogares'][0]['vc_usd'],'0');self.assertEqual(d['Hogares'][1]['salud_acceso'],'')
        self.assertTrue(any(e['id_hogar']==d['Hogares'][1]['id_hogar'] and e['campo']=='salud_acceso' and e['estado']=='NA' for e in d['Estados']))
    def test_ventas_descuadradas_no_bloquean(self):
        t=fixture();t['encuesta'].loc[0,'n_ventas']='2'
        d,a=adaptar_kobo(t)
        self.assertEqual(len(d['Hogares']),120)
        self.assertTrue(any(x['campo']=='n_ventas' for x in a))
    def test_na_estructural_y_duracion(self):
        t=fixture();e=t['encuesta']
        e.loc[0,'pago_inclusion']='SI';e.loc[0,'pago_incluido_usd']=''
        e['duracion_min']='';e['inicio_entrevista']='2026-12-01T09:00:00';e['fin_entrevista']='2026-12-01T09:40:00';e['pausas_min']='5'
        d,a=adaptar_kobo(t)
        self.assertTrue(any(x['id_hogar']==d['Hogares'][0]['id_hogar'] and x['campo']=='pago_incluido_usd' and x['estado']=='NA' for x in d['Estados']))
        self.assertEqual(d['Hogares'][0]['duracion_min'],'35.0')
    def test_huerfana(self):
        t=fixture();t['certificaciones'].loc[0,'_parent_index']='9999'
        with self.assertRaises(ErrorDatos): adaptar_kobo(t)
    def test_periodos_etapas_conteos(self):
        for campo,valor in [('periodo_inicio','2026-01-01'),('tipo_levantamiento','CAMPO'),('n_certificados','99')]:
            with self.subTest(campo=campo):
                t=fixture();t['encuesta'].loc[1,campo]=valor
                with self.assertRaises(ErrorDatos): adaptar_kobo(t)
    def test_c1_contradictorio(self):
        t=fixture();c=t['certificaciones'];c.loc[c._parent_index==c.loc[0,'_parent_index'],'cert_anual']='0'
        with self.assertRaises(ErrorDatos): adaptar_kobo(t)
    def test_relativizacion_constante_y_sentido(self):
        z,p=normalizar(pd.DataFrame({'A':[2,2,2],'B':[0,5,10]}),{'A':('ecologica',1),'B':('social',-1)})
        self.assertTrue(z.A.isna().all());self.assertEqual(z.B.tolist(),[1,.5,0]);self.assertFalse(bool(p.iloc[0].activo))
    def test_demo_completa_y_sensibilidad(self):
        r,z=ejecutar_archivo((ROOT/'demo/base_ficticia.json').read_bytes(),'demo.json',demo=True);r=json.loads(r)
        self.assertEqual(r['n_analizados'],120)
        bf=next(x for x in r['economicos'] if x['variable']=='bf_usd')
        self.assertEqual((bf['n_C0'],bf['n_C1']),(39,71));self.assertAlmostEqual(bf['diferencia_C1_C0'],1702.884112,places=5)
        with zipfile.ZipFile(io.BytesIO(z)) as f:
            self.assertIn('doctoral/reporte.html',f.namelist());self.assertIn('pregrado/indices_hogares.csv',f.namelist())
            self.assertEqual([g['nombre'] for g in r['graficas']['doctoral']],['beneficio_familiar'])
            self.assertEqual([g['nombre'] for g in r['graficas']['pregrado']],
                             ['biograma_indicadores','biograma_dimensiones','sostenibilidad','biograma_economica','biograma_ecologica','biograma_social'])
            import xml.etree.ElementTree as ET
            radar=ET.fromstring(f.read('pregrado/graficas/biograma_indicadores.svg'))
            etiquetas=[n.text for n in radar.iter('{http://www.w3.org/2000/svg}text')]
            for codigo in [f'{prefijo}{i}' for prefijo,total in [('E',5),('A',4),('S',6)] for i in range(1,total+1)]:
                self.assertEqual(etiquetas.count(codigo),1)
            for tesis, graficas in r['graficas'].items():
                for g in graficas:
                    ruta=f'{tesis}/graficas/{g["nombre"]}'
                    self.assertIn('Simulación ficticia',f.read(ruta+'.svg').decode('utf-8'))
                    self.assertTrue(f.read(ruta+'.png').startswith(b'\x89PNG'))
            normalizados=pd.read_csv(f.open('pregrado/resumen_indicadores_normalizados.csv'))
            detalle=pd.read_csv(f.open('pregrado/indicadores_crudos_normalizados.csv'))
            hogares=pd.read_csv(f.open('pregrado/indices_hogares.csv'))
            c1=detalle.merge(hogares[['id_hogar','grupo_cert']],on='id_hogar').query('grupo_cert=="C1"')
            e1=normalizados.query('grupo=="C1" and indice=="E1"').iloc[0]
            self.assertAlmostEqual(e1.media,c1.I_E1.mean())
            self.assertEqual(e1.n,c1.I_E1.count())
            for tesis in ('doctoral','pregrado'):
                for apartado in ('metodologia','resultados_discusion'):
                    borrador=r['documentos'][tesis][apartado]
                    self.assertEqual(f.read(f'{tesis}/{apartado}.md').decode('utf-8'),borrador)
                    self.assertIn('Simulación con hogares ficticios',borrador)
            self.assertIn('1702,88 USD/hogar/año',r['documentos']['doctoral']['resultados_discusion'])
            self.assertIn('115 de los 120 hogares',r['documentos']['pregrado']['resultados_discusion'])
            self.assertIn('Pachay Delgado, L. E. (2024)',r['documentos']['pregrado']['metodologia'])
            self.assertIn('978-92-9039-872-1',r['documentos']['pregrado']['metodologia'])
            d=pd.read_csv(f.open('doctoral/indicadores_hogares.csv'))
            self.assertTrue((d.bf_usd.dropna()<0).any());self.assertTrue((d.j_fam_8h==0).any())
            self.assertEqual(int(pd.read_csv(f.open('pregrado/indices_hogares.csv')).IS.notna().sum()),115)
    def test_kobo_piloto_inhabilita_inferencia(self):
        t=fixture();t['encuesta']['tipo_levantamiento']='PILOTO'
        t['encuesta']['id_hogar']=['FV-'+str(i+1).zfill(3) for i in range(120)]
        with patch('aplicacion.pd.read_excel',return_value=t):
            r,z=ejecutar_archivo(b'fixture de lectura, no archivo real','prueba.xlsx','aleatorio_simple_independiente')
        r=json.loads(r);self.assertEqual(r['etapa'],'PILOTO');self.assertEqual(r['diseno'],'NO_DEFINIDO')
        self.assertTrue(all(x['p']=='' for x in r['economicos']))
        self.assertEqual(r['n_analizados'],120)
        for tesis,docs in r['documentos'].items():
            self.assertIn('El piloto se procesó en modalidad descriptiva',docs['metodologia'])
            self.assertIn('## Referencias',docs['metodologia'])
            self.assertIn('La comparación de este indicador es descriptiva',docs['resultados_discusion'])
            self.assertNotIn('valor p de Welch',docs['resultados_discusion'])

    def test_campo_automatico_es_descriptivo(self):
        t=fixture();t['encuesta']['tipo_levantamiento']='CAMPO'
        t['encuesta']['id_hogar']=['FV-'+str(i+1).zfill(3) for i in range(120)]
        with patch('aplicacion.pd.read_excel',return_value=t):
            r,_=ejecutar_archivo(b'fixture de campo','prueba.xlsx')
        r=json.loads(r)
        self.assertEqual(r['etapa'],'CAMPO')
        self.assertEqual(r['diseno'],'NO_DEFINIDO')
        self.assertTrue(all(x['p']=='' for x in r['economicos']))
        self.assertIn('Datos de campo',r['graficas']['doctoral'][0]['svg'])
        self.assertIn('Esta ejecución se limitó a descripciones',r['documentos']['doctoral']['metodologia'])

    def test_biograma_no_cierra_perfil_incompleto(self):
        from graficas import telarana
        ejes={'economica':'Económica','ecologica':'Ecológica','social':'Social'}
        filas=[dict(grupo='C0',indice=eje,n=8,media=.5) for eje in ('economica','social')]
        filas += [dict(grupo='C1',indice=eje,n=9,media=.6) for eje in ejes]
        fig=telarana(filas,'PILOTO',ejes,'Biograma')
        perfiles=[linea for linea in fig.axes[0].lines if 'certificación' in linea.get_label().lower()]
        self.assertEqual([len(linea.get_xdata()) for linea in perfiles],[2,4])
        self.assertEqual(perfiles[0].get_linestyle(),'None')
        self.assertIn('C0 n=0 · C1 n=9',' '.join(texto.get_text() for texto in fig.axes[0].texts))

    # ---- Pruebas de la versión 0.6 ----
    def _piloto(self,n_por_grupo=4,keep=None):
        t=fixture();e=t['encuesta']
        sel=pd.concat([e[e.grupo_cert=='C0'].head(n_por_grupo),e[e.grupo_cert=='C1'].head(n_por_grupo)])
        e=sel.copy();e['tipo_levantamiento']='PILOTO';e['id_hogar']=['FV-'+str(i+1).zfill(3) for i in range(len(e))]
        c=t['certificaciones'];c=c[c._parent_index.isin(e._index)]
        e['n_certificados']=[str((c._parent_index==i).sum()) for i in e._index]
        return {'encuesta':e.reset_index(drop=True),'certificaciones':c.reset_index(drop=True)}
    def test_piloto_pequeno_de_extremo_a_extremo(self):
        t=self._piloto();self.assertEqual(len(t['encuesta']),8)
        with patch('aplicacion.pd.read_excel',return_value=t):
            r,z=ejecutar_archivo(b'fixture piloto','piloto.xlsx')
        r=json.loads(r)
        for ind in ('E1','E2'):
            fila=next(x for x in r['relativizacion'] if x['indicador']==ind)
            self.assertIn('n<21',fila['motivo']);self.assertEqual(fila['limite_inf'],fila['minimo_observado']);self.assertEqual(fila['n_recortados_sup'],0)
        self.assertEqual(r['etapa'],'PILOTO');self.assertEqual(r['n_analizados'],8)
        self.assertTrue(r['graficas']['pregrado']);self.assertTrue(r['graficas']['doctoral'])
        with zipfile.ZipFile(io.BytesIO(z)) as f: self.assertIn('pregrado/reporte.html',f.namelist())
    def test_relativizacion_robusta_no_comprime(self):
        # Con n=20 el P95 lineal interpola hacia el extremo (68); se usa n=100 para que el valor extremo caiga fuera de P95.
        x=pd.DataFrame({'E2':list(range(1,100))+[10000]});esp={'E2':('economica',1)}
        z0,_=normalizar(x,esp);self.assertLess(z0.E2.iloc[98],0.02)
        z1,p=normalizar(x,esp,'robusta');self.assertGreater(z1.E2.iloc[98],0.9)
        self.assertGreaterEqual(p.iloc[0].n_recortados_sup,1);self.assertEqual(p.iloc[0].maximo_observado,10000)
        self.assertEqual(p.iloc[0].metodo,'robusta')
    def test_a2_conserva_gradacion(self):
        x=pd.DataFrame({'A2':[0]*114+[1,2,3,4,5,6]});esp={'A2':('ecologica',-1)}
        z,p=normalizar(x,esp,'robusta');self.assertEqual(z.A2.nunique(),7);self.assertEqual(p.iloc[0].n_recortados_sup,0)
    def test_welch_grupo_vacio(self):
        from analisis_doctoral import welch
        d=pd.DataFrame({'grupo_cert':['C1','C1'],'bf_usd':[1.,2.]})
        self.assertEqual(welch(d,'bf_usd',False)['estado'],'No estimable: grupo vacío')
    def test_c1_sin_area_saf(self):
        t=fixture();e=t['encuesta'];c1=e[e.grupo_cert=='C1'].index[0];e.loc[c1,'area_saf_ha']=''
        with self.assertRaisesRegex(ErrorDatos,'superficie del SAF'): adaptar_kobo(t)
    def test_escala_fija_mantiene_ordinal_constante(self):
        x=pd.DataFrame({'S2':[1,1,1,1]});esp={'S2':('social',1)}
        _,p=normalizar(x,esp,'robusta');self.assertFalse(bool(p.iloc[0].activo))
        z,p=normalizar(x,esp,'escala_fija');self.assertTrue(bool(p.iloc[0].activo));self.assertTrue((z.S2==.5).all())
        with self.assertRaises(ErrorDatos): normalizar(pd.DataFrame({'S2':[1,3]}),esp,'escala_fija')
    def test_demo_variantes_y_valores_extremos(self):
        r,z=ejecutar_archivo((ROOT/'demo/base_ficticia.json').read_bytes(),'demo.json',demo=True)
        with zipfile.ZipFile(io.BytesIO(z)) as f:
            res=pd.read_csv(f.open('pregrado/sensibilidad_relativizacion_resumen.csv'))
            self.assertEqual(sorted(res.variante),['escala_fija','minmax','robusta'])
            self.assertTrue((res.n_IS==115).all())
            self.assertIn('pregrado/valores_extremos.csv',f.namelist());self.assertIn('pregrado/sensibilidad_relativizacion.csv',f.namelist())
            self.assertIn('Sensibilidad a la relativización',f.read('pregrado/reporte.html').decode('utf-8'))
            e=json.loads(f.read('doctoral/ejecucion.json'));self.assertEqual(e['version_app'],VERSION);self.assertEqual(VERSION,'0.6.0')
            self.assertIn('combinado',e['huella_codigo']);self.assertIn('comun.py',e['huella_codigo'])
            cr=pd.read_csv(f.open('doctoral/calidad_recuerdo.csv'));self.assertIn('desfase_media_meses',cr.columns)
            self.assertIn('bf_usd|con_registros',pd.read_csv(f.open('doctoral/sensibilidad.csv')).variable.tolist())
    def test_mezcla_simulacion_con_piloto(self):
        t=self._piloto();e=t['encuesta'].copy();e.loc[:1,'tipo_levantamiento']='SIMULACION';e.loc[:1,'id_hogar']=['SIM_1','SIM_2']
        borrados=set(e.loc[:1,'_index']);t['encuesta']=e
        d,a=adaptar_kobo(t);self.assertEqual(len(d['Hogares']),6)
        self.assertFalse(any(x['id_hogar'].startswith('SIM') for x in d['Hogares']+d['Certificaciones']))
        self.assertEqual(d['Metadatos'][1]['valor'],'PILOTO');self.assertEqual(len([x for x in a if x['campo']=='tipo_levantamiento']),2)
        self.assertFalse(set(t['certificaciones']._parent_index)<=borrados)
        t2=self._piloto();t2['encuesta'].loc[0,'tipo_levantamiento']='CAMPO'
        with self.assertRaises(ErrorDatos): adaptar_kobo(t2)
    def test_c1_con_certificado_parcial_importa_con_aviso(self):
        t=fixture();c=t['certificaciones'];e=t['encuesta']
        c1=e[e.grupo_cert=='C1']._index.iloc[0];fila=c[c._parent_index==c1].iloc[[0]].copy()
        fila['esquema_nombre']='OTRO';fila['cert_anual']='0';fila['cert_todo']='0'
        t['certificaciones']=pd.concat([c,fila],ignore_index=True);e.loc[e._index==c1,'n_certificados']=str((t['certificaciones']._parent_index==c1).sum())
        d,a=adaptar_kobo(t);self.assertTrue(any('parcial' in x['mensaje'] for x in a))
        c=t['certificaciones'];c.loc[c._parent_index==c1,'cert_anual']='0'
        with self.assertRaises(ErrorDatos): adaptar_kobo(t)
    def test_exportacion_vacia_y_con_etiquetas(self):
        with self.assertRaisesRegex(ErrorDatos,'no contiene entrevistas'): adaptar_kobo({'encuesta':pd.DataFrame(columns=['id_hogar','consiente'])})
        with self.assertRaisesRegex(ErrorDatos,'Valores y encabezados XML'): adaptar_kobo({'encuesta':pd.DataFrame({'Código del hogar':['A'],'¿Acepta participar?':['Sí']})})
    def test_desfase_de_recuerdo(self):
        t=fixture();t['encuesta']['fecha']='2026-12-02'
        with patch('aplicacion.pd.read_excel',return_value=t):
            r,z=ejecutar_archivo(b'fixture desfase','desfase.xlsx')
        with zipfile.ZipFile(io.BytesIO(z)) as f:
            d=pd.read_csv(f.open('doctoral/indicadores_hogares.csv'))
            self.assertAlmostEqual(d.desfase_meses.iloc[0],32/30.4375,places=6);self.assertAlmostEqual(d.desfase_meses.iloc[0],1.05,delta=0.05)
            self.assertIn('doctoral/calidad_recuerdo.csv',f.namelist())
    def test_fecha_desde_marcas_de_kobo(self):
        t=fixture();t['encuesta']['fecha']='';t['encuesta']['today']='2026-12-05';d,_=adaptar_kobo(t)
        self.assertEqual(d['Hogares'][0]['fecha'],'2026-12-05')

if __name__=='__main__': unittest.main()
