"""Relativización conjunta y comparación del índice. Uso: python analisis_pregrado.py entrada.xlsx --salida carpeta"""
from pathlib import Path
import sys, argparse, math
sys.path.insert(0,str(Path(__file__).resolve().parent/"_deps_prueba"))
import numpy as np
import pandas as pd
from comun import cargar, guardar, reporte, config, ErrorDatos
from analisis_doctoral import welch, holm

ESPEC={
    "E1":("economica",1),"E2":("economica",1),"E3":("economica",1),"E4":("economica",1),"E5":("economica",1),
    "A1":("ecologica",1),"A2":("ecologica",-1),"A3":("ecologica",-1),"A4":("ecologica",1),
    "S1":("social",-1),"S2":("social",1),"S3":("social",1),"S4":("social",-1),"S5":("social",1),"S6":("social",1),
}

def crudos(d):
    x=pd.DataFrame(index=d.index)
    x["E1"]=d.cfp_usd/(d.gi_usd+d.p_usd).where(d.gi_usd+d.p_usd>0)
    x["E2"]=d.bf_persona_usd
    fuentes=d[["vc_usd","vo_usd","ac_usd","o_negocio_usd","o_trab_usd","o_transf_usd"]]
    x["E3"]=(fuentes>0).sum(axis=1).where(fuentes.notna().all(axis=1))
    x["E4"]=d.registro_econ; x["E5"]=d.apoyo_aplicado
    x["A1"]=d[[f"pract_{i}" for i in range(1,5)]].sum(axis=1,min_count=4)
    x["A2"]=d.n_aplic_plag; x["A3"]=d.conv_bosque; x["A4"]=d.arboles_especies_cat
    x["S1"]=d.alim_reduc_cat; x["S2"]=d.salud_acceso; x["S3"]=d.escuela_asist
    x["S4"]=d.transp_dific; x["S5"]=d.decision_part; x["S6"]=d.satisf_saf
    return x

METODOS=("minmax","robusta","escala_fija")
CLASES=["<0.2","0.2 a <0.4","0.4 a <0.6","0.6 a <0.8","0.8 a 1"]
CRUDOS_EXTREMOS=["vc_usd","vo_alim_usd","vo_otro_usd","ac_alim_usd","ac_otro_usd","cc_ins_usd","cc_moc_usd","cc_trans_usd",
                 "cc_cert_usd","cc_otros_usd","bf_usd","area_saf_ha","dias_fam_decl","n_aplic_plag"]

def normalizar(x,espec,metodo="minmax",rel=None):
    """Lleva cada indicador a 0-1 sobre todos los hogares elegibles conjuntos (nunca por grupo).
    minmax: mínimo y máximo muestrales (Sepúlveda et al., 2008).
    robusta: igual, pero los indicadores continuos usan los percentiles de rel['percentiles'] y se recortan a ese rango.
    escala_fija: ordinales y conteos con los límites teóricos de rel['escalas_fijas']; continuos como en robusta.
      Con escala fija un indicador constante en la muestra NO se excluye (M>m por definición); solo se excluye si no hay datos."""
    if metodo not in METODOS: raise ErrorDatos(f"Método de relativización desconocido: {metodo}")
    if metodo!="minmax" and rel is None: rel=config()["pregrado"]["relativizacion"]
    z=pd.DataFrame(index=x.index); parametros=[]
    for c,(dim,signo) in espec.items():
        v=x[c]; omin=v.min(); omax=v.max(); n=int(v.notna().sum()); motivo=""; ninf=nsup=0
        m,M=omin,omax; vv=v
        if metodo!="minmax" and c in rel["indicadores_continuos"]:
            nmin=rel.get("n_min_percentiles",21)
            if 0<n<nmin: motivo=f"n<{nmin}: percentiles no estimables con estabilidad; se usa mín-máx"
            elif n:
                m,M=[float(v.quantile(q)) for q in rel["percentiles"]]
                if m==M and omin<omax: m,M=omin,omax; motivo="Percentiles coinciden: se usaron mínimo y máximo observados"
                ninf=int((v<m).sum()); nsup=int((v>M).sum()); vv=v.clip(m,M)
        elif metodo=="escala_fija" and c in rel["escalas_fijas"]:
            m,M=rel["escalas_fijas"][c]
            if n and (omin<m or omax>M): raise ErrorDatos(f"{c}: valores fuera de la escala fija [{m}, {M}]")
        activo=bool(pd.notna(m) and pd.notna(M) and M>m and n>0)
        if not activo: motivo="Sin datos o constante: excluido globalmente"
        parametros.append(dict(indicador=c,dimension=dim,direccion=signo,minimo=m,maximo=M,n_valido=n,activo=activo,motivo=motivo,
                               metodo=metodo,minimo_observado=omin,maximo_observado=omax,limite_inf=m,limite_sup=M,
                               n_recortados_inf=ninf,n_recortados_sup=nsup))
        z[c]=(vv-m)/(M-m) if activo and signo==1 else ((M-vv)/(M-m) if activo else np.nan)
    return z,pd.DataFrame(parametros)

def dimensiones(z,param,na,cfg):
    resultado=pd.DataFrame(index=z.index)
    for dim in ("economica","ecologica","social"):
        cols=param.loc[(param.dimension==dim)&param.activo,"indicador"].tolist()
        if not cols:
            resultado[dim]=np.nan;resultado[dim+"_validos"]=0;resultado[dim+"_aplicables"]=0;continue
        aplicables=(~na[cols]).sum(axis=1)
        validos=z[cols].notna().sum(axis=1)
        umbral=np.ceil(aplicables*cfg["min_cobertura"])
        cumple=(aplicables>0)&(validos>=umbral)
        if dim=="social": cumple &= validos>=cfg["social_min_validos"]
        resultado[dim]=z[cols].mean(axis=1).where(cumple)
        resultado[dim+"_validos"]=validos;resultado[dim+"_aplicables"]=aplicables
    pesos=cfg["pesos_dimensiones"]
    if not np.isclose(sum(pesos.values()),1): raise ErrorDatos("Pesos de dimensiones deben sumar uno")
    resultado["IS"]=sum(resultado[c]*pesos[c] for c in ("economica","ecologica","social"))
    comunes=[c for c in ["S1","S4","S6"] if c in z and param.set_index("indicador").loc[c,"activo"]]
    resultado["social_comun"]=z[comunes].mean(axis=1).where(z[comunes].notna().all(axis=1)) if comunes else np.nan
    resultado["IS_comun"]=resultado.economica*pesos["economica"]+resultado.ecologica*pesos["ecologica"]+resultado.social_comun*pesos["social"]
    return resultado

NOMBRES_METODO={"minmax":"min-máx clásico de Sepúlveda et al., 2008","robusta":"robusta con percentiles","escala_fija":"escala fija"}

def nota_metodo(rel,principal):
    """Frase del reporte construida desde la configuración."""
    p_inf,p_sup=[f"P{q*100:g}" for q in rel["percentiles"]]; cont=", ".join(rel["indicadores_continuos"]); nmin=rel.get("n_min_percentiles",21)
    if principal=="minmax": return "Método principal de relativización: min-máx clásico; todos los indicadores usan el mínimo y máximo observados, sin recorte."
    ordinales="los ordinales y conteos usan los límites teóricos de cada escala" if principal=="escala_fija" else "los ordinales y conteos usan el mínimo y máximo observados"
    return (f"Método principal de relativización: {NOMBRES_METODO[principal]}. Los continuos ({cont}) usan límites {p_inf}–{p_sup} y se recortan a ese rango; {ordinales}. "
            f"Si {p_inf} y {p_sup} coinciden o el indicador tiene menos de {nmin} valores válidos, se usan el mínimo y máximo observados.")

def sensibilidad(calculos,principal):
    """Compara las variantes de relativización; descriptivo, sin valores p."""
    filas=[];resumen=[];ref=calculos[principal]["IS"]; clase_ref=calculos[principal]["clase_relativa"].astype(object)
    for metodo,ind in calculos.items():
        for g,sub in ind.groupby("grupo_cert"):
            for c in ["economica","ecologica","social","IS"]:
                a=sub[c].dropna();filas.append(dict(variante=metodo,grupo=g,indice=c,n=len(a),media=a.mean(),mediana=a.median()))
        m1=ind.loc[ind.grupo_cert=="C1","IS"].dropna();m0=ind.loc[ind.grupo_cert=="C0","IS"].dropna()
        par=pd.concat([ind.IS,ref],axis=1,keys=["a","b"]).dropna()
        rho=par.a.corr(par.b,method="spearman") if len(par)>=3 else np.nan
        cambia=int((ind.clase_relativa.astype(object).fillna("NC")!=clase_ref.fillna("NC")).sum())
        resumen.append(dict(variante=metodo,n_IS=int(ind.IS.notna().sum()),
            diferencia_media_IS_C1_C0=float(m1.mean()-m0.mean()) if len(m1) and len(m0) else np.nan,
            rho_spearman_IS_vs_principal=rho,n_hogares_cambian_clase=cambia))
    return pd.DataFrame(filas),pd.DataFrame(resumen)

def valores_extremos(d,x,param_robusta):
    """Lista valores para revisar digitación; no corrige ni excluye nada."""
    filas=[]
    for r in param_robusta.itertuples():
        if r.indicador not in x or r.n_recortados_inf+r.n_recortados_sup==0: continue
        v=x[r.indicador]
        for lado,mask in (("inferior",v<r.limite_inf),("superior",v>r.limite_sup)):
            for i in v.index[mask.fillna(False)]:
                filas.append(dict(id_hogar=d.at[i,"id_hogar"],grupo_cert=d.at[i,"grupo_cert"],variable=r.indicador,valor=v[i],
                                  limite_inf=r.limite_inf,limite_sup=r.limite_sup,criterio=f"Recorte por percentil P5–P95 (no implica error; revisar solo si también es extremo por 3·IQR); lado {lado}"))
    for c in CRUDOS_EXTREMOS:
        if c not in d: continue
        v=d[c].dropna()
        if len(v)<5: continue
        q1,q3=v.quantile(.25),v.quantile(.75); iqr=q3-q1
        if iqr==0: continue  # con IQR nulo los límites no discriminan; evita marcar todo valor distinto de la moda
        lo,hi=q1-3*iqr,q3+3*iqr
        for i in v.index[(v<lo)|(v>hi)]:
            filas.append(dict(id_hogar=d.at[i,"id_hogar"],grupo_cert=d.at[i,"grupo_cert"],variable=c,valor=v[i],limite_inf=lo,limite_sup=hi,
                              criterio="fuera de Q1-3*IQR y Q3+3*IQR"))
    return pd.DataFrame(filas,columns=["id_hogar","grupo_cert","variable","valor","limite_inf","limite_sup","criterio"])

def ejecutar(entrada,salida):
    out=Path(salida);cfg=config(); d,estados,md=cargar(entrada,out); x=crudos(d); espec=ESPEC.copy()
    if cfg["pregrado"]["incluir_agua"]:
        ap=d[[f"agua_aplica_{i}" for i in range(1,4)]]
        total=ap.sum(axis=1,min_count=3)
        valores=[]
        for i,row in d.iterrows():
            pert=[j for j in (1,2,3) if row[f"agua_aplica_{j}"]==1]
            vals=[row[f"agua_{j}"] for j in pert]
            valores.append(np.mean(vals) if vals and all(pd.notna(v) for v in vals) and ap.loc[i].notna().all() else np.nan)
        x["A5"]=valores;espec["A5"]=("ecologica",1)
    # Solo NA estructural reduce el denominador. NS/NR/vacío no lo reducen.
    na=pd.DataFrame(False,index=d.index,columns=x.columns)
    mapa={"salud_acceso":"S2","escuela_asist":"S3","decision_part":"S5"}
    for r in estados.itertuples():
        if r.estado=="NA" and r.campo in mapa:
            na.loc[d.index[d.id_hogar==r.id_hogar],mapa[r.campo]]=True
    if "A5" in x:
        na["A5"]=d[[f"agua_aplica_{i}" for i in (1,2,3)]].eq(0).all(axis=1)
    rel=cfg["pregrado"]["relativizacion"]; principal=rel["metodo"]
    def calcular(metodo):
        z,param=normalizar(x,espec,metodo,rel); ind=dimensiones(z,param,na,cfg["pregrado"])
        ind.insert(0,"grupo_cert",d.grupo_cert);ind.insert(0,"id_hogar",d.id_hogar)
        ind["clase_relativa"]=pd.cut(ind.IS,bins=[-1e-10,.2,.4,.6,.8,1.0000001],labels=CLASES,right=False)
        return z,param,ind
    z,param,indices=calcular(principal)
    resumen=[]
    for g,s in indices.groupby("grupo_cert"):
        for c in ["economica","ecologica","social","IS","social_comun","IS_comun"]:
            a=s[c].dropna();resumen.append(dict(grupo=g,indice=c,n=len(a),no_calculable=len(s)-len(a),media=a.mean(),de=a.std(),mediana=a.median(),p25=a.quantile(.25),p75=a.quantile(.75)))
    permitido=md.get("diseno")=="aleatorio_simple_independiente"
    comparaciones=holm(pd.DataFrame([welch(indices,c,permitido) for c in ["economica","ecologica","social","IS","social_comun","IS_comun"]]))
    detalle=x.add_prefix("crudo_").join(z.add_prefix("I_")); detalle.insert(0,"id_hogar",d.id_hogar)
    cobertura=[]
    resumen_normalizados=[]
    activos=param.loc[param.activo,'indicador'].tolist()
    for g,s in d.groupby("grupo_cert"):
        for c in x:
            vals=x.loc[s.index,c];cobertura.append(dict(grupo=g,indicador=c,n_total=len(s),n_valido=int(vals.notna().sum()),n_NA=int(na.loc[s.index,c].sum()),n_otros_faltantes=int((vals.isna()&~na.loc[s.index,c]).sum())))
        for c in activos:
            valores=z.loc[s.index,c].dropna()
            resumen_normalizados.append(dict(grupo=g,indice=c,n=len(valores),media=valores.mean()))
    calculos={m:(calcular(m)[2] if m!=principal else indices) for m in METODOS}
    sens,sens_resumen=sensibilidad(calculos,principal)
    param_rob=param if principal=="robusta" else normalizar(x,espec,"robusta",rel)[1]
    extremos=valores_extremos(d,x,param_rob)
    for name,t in {"sensibilidad_relativizacion":sens,"sensibilidad_relativizacion_resumen":sens_resumen,"valores_extremos":extremos,
                   "indicadores_crudos_normalizados":detalle,"parametros_relativizacion":param,"indices_hogares":indices,
                   "resumen_indices":pd.DataFrame(resumen),"comparaciones_indices":comparaciones,"cobertura_indicadores":pd.DataFrame(cobertura),
                   "resumen_indicadores_normalizados":pd.DataFrame(resumen_normalizados,columns=['grupo','indice','n','media'])}.items(): guardar(t,out/(name+".csv"))
    reporte(out,"Sostenibilidad por relativización conjunta",md,[("Resumen de dimensiones e índices",pd.DataFrame(resumen)),("Comparación C1 frente a C0",comparaciones),("Referencias comunes de relativización",param),
                                                              ("Sensibilidad a la relativización: resumen",sens_resumen),("Sensibilidad a la relativización: índices por grupo",sens),
                                                              ("Valores extremos para revisar digitación",extremos)],
            [nota_metodo(rel,principal),
             "Límites calculados sobre todos los hogares elegibles del archivo, incluidos C2/C3, una sola vez; nunca por grupo de certificación.",
             "Variantes de sensibilidad ("+", ".join(NOMBRES_METODO[m] for m in METODOS if m!=principal)+"): se informan solo como sensibilidad; las diferencias C1−C0 por variante son descriptivas y no llevan valor p.",
             "La tabla de valores extremos sirve para revisar digitación en el origen; no corrige, excluye ni modifica ningún dato.",
             "Índices relativos a esta muestra. Uno no acredita sostenibilidad absoluta; una etiqueta baja no demuestra colapso.",
             "Con min-máx o percentiles, los indicadores constantes se excluyen para todos los hogares. Con escala fija un indicador constante sigue activo. Si desaparece una dimensión, no se calcula IS.",
             "Cobertura mínima por dimensión 80% de indicadores aplicables; social exige además cuatro válidos. NS y NR no son NA.",
             "IS_comun usa la dimensión social común S1 S4 S6 como sensibilidad; no reemplaza silenciosamente el IS principal.",
             "La certificación no otorga puntos. Los mismos indicadores y referencias se aplican a C0 y C1.",
             "No comparar índices de archivos diferentes sin fijar la misma referencia de normalización. Revisar los parámetros exportados."])
    print(f"Pregrado terminado: {out.resolve()}")

if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("entrada");p.add_argument("--salida",default="resultados_pregrado");a=p.parse_args()
    try: ejecutar(a.entrada,a.salida)
    except ErrorDatos as e:p.exit(2,"Datos no analizables: "+str(e)+"\n")
