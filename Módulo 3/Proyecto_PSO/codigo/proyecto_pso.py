import numpy as np
import pandas as pd
import matplotlib.pyplot as plt
import pyswarms as ps

np.random.seed(0) 
# PASO 1: Leer los datos y pasar las coordenadas a metros
datos = pd.read_csv("Datos_Guasave.csv")
print(datos.head())

# convierte cada columna en un arreglo de NumPy
humedad = datos["humedad"].values
cultivo = datos["cultivo"].values
elevacion = datos["elevacion"].values
salinidad = datos["salinidad"].values
temperatura = datos["temperatura"].values
latitud = datos["latitud"].values
longitud = datos["longitud"].values

numero_de_puntos = len(datos)

# 1 grado de latitud = 111,320 m (40,075 km / 360)
# 1 grado de longitud = 111,320 m x cos(latitud)
metros_por_grado_latitud = 111320
metros_por_grado_longitud = 111320 * np.cos(np.radians(np.mean(latitud)))

latitud_minima = np.min(latitud)
longitud_minima = np.min(longitud)

x = (longitud - longitud_minima) * metros_por_grado_longitud
y = (latitud - latitud_minima) * metros_por_grado_latitud

ancho_campo = np.max(x)
alto_campo = np.max(y)

print("Puntos leidos:", numero_de_puntos)
print("Tamano del campo:", round(ancho_campo), "x", round(alto_campo), "m")

# Evaluacion para saber si el cultivo esta seco
# Fraccion de agotamiento de cada cultivo, CC y PDP obtenido de la FAO-56
fraccion_agotamiento = {"Maíz": 0.55, "Tomate": 0.40, "Chile": 0.30}
capacidad_de_campo = 35  
punto_de_marchitez = 23  

# Humedad minima de cada cultivo
humedad_minima = {}
for nombre_cultivo in fraccion_agotamiento:
    p = fraccion_agotamiento[nombre_cultivo]
    humedad_minima[nombre_cultivo] = capacidad_de_campo - p * (capacidad_de_campo - punto_de_marchitez)

print("Humedad minima por cultivo:", humedad_minima)

#Funcion que obtiene si el punto esta seco basado en su humedad del punto y la humedad minima del cultivo
def calcular_sequedad(humedad):
    sequedad = np.zeros(numero_de_puntos)
    for i in range(numero_de_puntos):
        falta = humedad_minima[cultivo[i]] - humedad[i]
        if falta < 0:
            falta = 0  #si el cultivo esta por encima de la humedad minima entones esta bien y se guarda como cero
        sequedad[i] = falta
    return sequedad


# Variabilidad de la humedad
numero_de_vecinos = 5

# Calcula que tan cambiante es la humedad alrededor de cada punto.
# Si la humedad es muy distinta entre un punto y sus 5 vecinos, un sensor lejano
# no representa bien esa zona, por lo que el punto necesita un sensor mas cerca.
def calcular_variabilidad(humedad):
    variabilidad = np.zeros(numero_de_puntos)
    for i in range(numero_de_puntos):
        distancias = np.sqrt((x - x[i]) ** 2 + (y - y[i]) ** 2)
        # argsort ordena los puntos del mas cercano al mas lejano y regresa sus posiciones.
        # Tomamos los primeros 6: el mismo punto (distancia 0) y sus 5 vecinos.
        mas_cercanos = np.argsort(distancias)[0:numero_de_vecinos + 1]
        variabilidad[i] = np.std(humedad[mas_cercanos])
    return variabilidad


# Exceso de sal
# Salinidad maxima que aguanta cada cultivo sin perder rendimiento, en dS/m obtenida de la FAO-29
salinidad_tolerada = {"Maíz": 1.7, "Tomate": 2.5, "Chile": 1.5}

#Esta funcion analiza si el punto evaludo tiene exceso de sal comparando su salinidad con el limite tolerado por cultivo
def calcular_exceso_de_sal(salinidad):
    exceso_de_sal = np.zeros(numero_de_puntos)
    for i in range(numero_de_puntos):
        exceso = salinidad[i] - salinidad_tolerada[cultivo[i]]
        if exceso < 0:
            exceso = 0  # debajo del limite la sal no afecta se guarda como 0
        exceso_de_sal[i] = exceso
    return exceso_de_sal


# Calcula cuantos metros esta cada punto por debajo del punto mas alto del campo.
# Las zonas bajas drenan peor y acumulan agua y sales, por lo que necesitan un sensor mas cerca.
def calcular_zona_baja(elevacion):
    return np.max(elevacion) - elevacion


# Normalizar cada factor entre 0 y 1
# Lleva los valores de un factor a una escala de 0 a 1 (normalizacion min-max).
# Se usa porque cada factor tiene unidades distintas (%, dS/m, m, °C) y asi ninguno
# pesa mas solo por tener numeros mas grandes.
def normalizar(valores):
    minimo = np.min(valores)
    maximo = np.max(valores)
    if maximo == minimo: 
        return np.zeros(len(valores))
    return (valores - minimo) / (maximo - minimo)

# Combinar los factores con pesos para obtener la importancia
peso_sequedad = 0.35
peso_variabilidad = 0.15
peso_sal = 0.25
peso_zona_baja = 0.15
peso_calor = 0.10

#Se calcula la importancia de los puntos 
def calcular_importancia(humedad, elevacion, salinidad, temperatura):
    sequedad = normalizar(calcular_sequedad(humedad))
    variabilidad = normalizar(calcular_variabilidad(humedad))
    exceso_de_sal = normalizar(calcular_exceso_de_sal(salinidad))
    zona_baja = normalizar(calcular_zona_baja(elevacion))
    calor = normalizar(temperatura)

    importancia = (peso_sequedad * sequedad
                   + peso_variabilidad * variabilidad
                   + peso_sal * exceso_de_sal
                   + peso_zona_baja * zona_baja
                   + peso_calor * calor)
    return importancia


importancia = calcular_importancia(humedad, elevacion, salinidad, temperatura)

# Funcion de costo

#distancia al sensor mas cercano
def distancia_al_sensor_mas_cercano(posicion):
    cantidad_de_sensores = len(posicion) // 2

    # distancia de todos los puntos a cada sensor (una lista por sensor)
    distancias_por_sensor = []
    for s in range(cantidad_de_sensores):
        sensor_x = posicion[2 * s]
        sensor_y = posicion[2 * s + 1]
        distancia = np.sqrt((x - sensor_x) ** 2 + (y - sensor_y) ** 2)
        distancias_por_sensor.append(distancia)

    # para cada punto nos quedamos con la distancia a su sensor mas cercano
    return np.min(distancias_por_sensor, axis=0)

#Costo = Σ Iᵢ · dᵢ
def costo_de_un_acomodo(posicion, importancia):
    distancia = distancia_al_sensor_mas_cercano(posicion)
    costo = np.sum(importancia * distancia)
    return costo


# PySwarms manda todas las particulas juntas y espera un costo por particula
# Calcula el costo de las 50 particulas y los regresa en un arreglo de numpy para PySwarms
def funcion_objetivo(particulas, importancia):
    costos = []
    for particula in particulas:
        costos.append(costo_de_un_acomodo(particula, importancia))
    return np.array(costos)



#Configurar y correr PySwarms
numero_de_sensores = int(input("Cuantos sensores quieres colocar? "))
numero_de_particulas = 50    
numero_de_iteraciones = 300
opciones = {"w": 0.729, "c1": 1.49445, "c2": 1.49445}  #Valores establecidos por Clerc y Kennedy Inercia, componente cognitivo y social


def correr_pso(importancia, numero_de_sensores):
    # Limites del campo para cada coordenada (x, y) de cada sensor, PySwarms los pide como arreglos de numpy    
    limite_inferior = []
    limite_superior = []
    for s in range(numero_de_sensores):
        limite_inferior.append(0)
        limite_inferior.append(0)
        limite_superior.append(ancho_campo)
        limite_superior.append(alto_campo)
    limite_inferior = np.array(limite_inferior)
    limite_superior = np.array(limite_superior)

    optimizador = ps.single.GlobalBestPSO(n_particles=numero_de_particulas,
                                          dimensions=2 * numero_de_sensores,
                                          options=opciones,
                                          bounds=(limite_inferior, limite_superior))
    mejor_costo, mejor_posicion = optimizador.optimize(funcion_objetivo,
                                                       iters=numero_de_iteraciones,
                                                       importancia=importancia,
                                                       verbose=False)
    return mejor_costo, mejor_posicion, optimizador.cost_history


mejor_costo, mejor_posicion, historial = correr_pso(importancia, numero_de_sensores)
print("Mejor costo:", round(mejor_costo))

# Pasar el resultado a lat/lon y graficar
print("\nUbicacion de los sensores:")
for s in range(numero_de_sensores):
    sensor_x = mejor_posicion[2 * s]
    sensor_y = mejor_posicion[2 * s + 1]
    sensor_longitud = sensor_x / metros_por_grado_longitud + longitud_minima
    sensor_latitud = sensor_y / metros_por_grado_latitud + latitud_minima
    print("Sensor", s + 1, ": lat", round(sensor_latitud, 6), " lon", round(sensor_longitud, 6))


def graficar_acomodo(posicion, importancia, titulo, nombre_archivo):
    sensores_x = []
    sensores_y = []
    for s in range(len(posicion) // 2):
        sensores_x.append(posicion[2 * s])
        sensores_y.append(posicion[2 * s + 1])

    plt.figure(figsize=(8, 7))
    plt.scatter(x, y, c=importancia, cmap="Blues", s=60, edgecolors="gray", label="Puntos de muestreo")
    plt.colorbar(label="Importancia (0 a 1)")
    plt.scatter(sensores_x, sensores_y, c="red", marker="X", s=200, label="Sensores")
    plt.xlabel("x (m)")
    plt.ylabel("y (m)")
    plt.title(titulo)
    plt.legend()
    plt.savefig(nombre_archivo)


graficar_acomodo(mejor_posicion, importancia, "Ubicacion de sensores con PSO", "mapa_sensores.png")

plt.figure()
plt.plot(historial)
plt.xlabel("Iteracion")
plt.ylabel("Mejor costo")
plt.title("Convergencia del PSO")
plt.savefig("convergencia.png")

# Pruebas
# Prueba 1: PSO contra sensores al azar y en cuadricula
def acomodo_al_azar(numero_de_sensores):
    posicion = []
    for s in range(numero_de_sensores):
        posicion.append(np.random.uniform(0, ancho_campo))
        posicion.append(np.random.uniform(0, alto_campo))
    return np.array(posicion)

# Reparte los sensores parejo en una cuadricula y pone cada uno al centro de su cuadro, sirve para comparar contra el PSO
def acomodo_en_cuadricula(numero_de_sensores):
    columnas = int(np.ceil(np.sqrt(numero_de_sensores)))
    filas = int(np.ceil(numero_de_sensores / columnas))
    posicion = []
    for fila in range(filas):
        for columna in range(columnas):
            if len(posicion) < 2 * numero_de_sensores:
                posicion.append((columna + 0.5) * ancho_campo / columnas)
                posicion.append((fila + 0.5) * alto_campo / filas)
    return np.array(posicion)


# Eficiencia hidrica: distancia promedio al 25% de los puntos criticos desde
# su sensor mas cercano. Entre mas cerca, mejor se detecta a tiempo donde falta agua.
def distancia_a_puntos_criticos(posicion, importancia):
    distancia = distancia_al_sensor_mas_cercano(posicion)
    limite_critico = np.percentile(importancia, 75)
    distancias_criticas = []
    for i in range(numero_de_puntos):
        if importancia[i] >= limite_critico:
            distancias_criticas.append(distancia[i])
    return np.mean(distancias_criticas)

# Genera 1000 acomodos al azar y promedia su costo y su distancia a puntos criticos
costos_al_azar = []
criticos_al_azar = []
for intento in range(1000):
    posicion_azar = acomodo_al_azar(numero_de_sensores)
    costos_al_azar.append(costo_de_un_acomodo(posicion_azar, importancia))
    criticos_al_azar.append(distancia_a_puntos_criticos(posicion_azar, importancia))
costo_azar = np.mean(costos_al_azar)
critico_azar = np.mean(criticos_al_azar)

# Acomodo en cuadricula se calcula una sola vez porque siempre da el mismo resultado
posicion_cuadricula = acomodo_en_cuadricula(numero_de_sensores)
costo_cuadricula = costo_de_un_acomodo(posicion_cuadricula, importancia)
critico_cuadricula = distancia_a_puntos_criticos(posicion_cuadricula, importancia)

# distancia a puntos criticos del PSO
critico_pso = distancia_a_puntos_criticos(mejor_posicion, importancia)

print("\nPRUEBA 1: comparacion de metodos")
print("Al azar (promedio de 1000): costo", round(costo_azar), " distancia a puntos criticos", round(critico_azar), "m")
print("Cuadricula:                 costo", round(costo_cuadricula), " distancia a puntos criticos", round(critico_cuadricula), "m")
print("PSO:                        costo", round(mejor_costo), " distancia a puntos criticos", round(critico_pso), "m")
print("Mejora del PSO contra el azar:", round(100 * (1 - mejor_costo / costo_azar), 1), "%")
print("Mejora del PSO contra la cuadricula:", round(100 * (1 - mejor_costo / costo_cuadricula), 1), "%")

plt.figure()
plt.bar(["Al azar", "Cuadricula", "PSO"], [costo_azar, costo_cuadricula, mejor_costo])
plt.ylabel("Costo (menor es mejor)")
plt.title("Comparacion de metodos de colocacion")
plt.savefig("comparacion_metodos.png")

# Prueba 2: 10 corridas
costos_de_corridas = []
for corrida in range(10):
    costo, posicion, hist = correr_pso(importancia, numero_de_sensores)
    costos_de_corridas.append(costo)

print("\nPRUEBA 2: 10 corridas")
print("Promedio:", round(np.mean(costos_de_corridas)), " Desviacion estandar:", round(np.std(costos_de_corridas)))
print("Mejor:", round(np.min(costos_de_corridas)), " Peor:", round(np.max(costos_de_corridas)))

# Prueba 3: costo segun el numero de sensores
cantidades = [1, 2, 3, 4, 5, 6, 7, 8, 9, 10]
costos_por_cantidad = []
for cantidad in cantidades:
    costo, posicion, hist = correr_pso(importancia, cantidad)
    costos_por_cantidad.append(costo)

print("\nPRUEBA 3: numero de sensores")
for i in range(len(cantidades)):
    print(cantidades[i], "sensores -> costo", round(costos_por_cantidad[i]))

plt.figure()
plt.plot(cantidades, costos_por_cantidad, marker="o")
plt.xlabel("Numero de sensores")
plt.ylabel("Mejor costo")
plt.title("Costo segun el numero de sensores")
plt.savefig("numero_de_sensores.png")

# Prueba 4: distintos terrenos
elevacion_plana = np.full(numero_de_puntos, 30.0)
elevacion_con_pendiente = 10 + 40 * (x / ancho_campo)  # Terreno con pendiente: sube parejo de 10 m (izquierda) a 50 m (derecha)
salinidad_con_zona_salina = salinidad.copy()
# Zona salina: suma +2 dS/m a los puntos del cuadrante inferior izquierdo
for i in range(numero_de_puntos):
    if x[i] < ancho_campo / 2 and y[i] < alto_campo / 2: 
        salinidad_con_zona_salina[i] = salinidad[i] + 2

nombres_terrenos = ["Real", "Plano", "Con pendiente", "Con zona salina"]
archivos_terrenos = ["terreno_real.png", "terreno_plano.png", "terreno_pendiente.png", "terreno_salino.png"]
elevaciones_terrenos = [elevacion, elevacion_plana, elevacion_con_pendiente, elevacion]
salinidades_terrenos = [salinidad, salinidad, salinidad, salinidad_con_zona_salina]

print("\nPRUEBA 4: distintos terrenos")
for t in range(len(nombres_terrenos)):
    importancia_terreno = calcular_importancia(humedad, elevaciones_terrenos[t], salinidades_terrenos[t], temperatura)

    # se toma la mejor de 3 corridas para cada terreno
    mejor_costo_terreno = None
    mejor_posicion_terreno = None
    for corrida in range(3):
        costo, posicion, hist = correr_pso(importancia_terreno, numero_de_sensores)
        if mejor_costo_terreno is None or costo < mejor_costo_terreno:
            mejor_costo_terreno = costo
            mejor_posicion_terreno = posicion

    costos_azar_terreno = []
    for intento in range(1000):
        costos_azar_terreno.append(costo_de_un_acomodo(acomodo_al_azar(numero_de_sensores), importancia_terreno))
    promedio_azar_terreno = np.mean(costos_azar_terreno)
    costo_cuadricula_terreno = costo_de_un_acomodo(posicion_cuadricula, importancia_terreno)

    mejora_azar = 100 * (1 - mejor_costo_terreno / promedio_azar_terreno)
    mejora_cuadricula = 100 * (1 - mejor_costo_terreno / costo_cuadricula_terreno)
    print(nombres_terrenos[t], ": PSO", round(mejor_costo_terreno),
          " azar", round(promedio_azar_terreno), "(mejora", round(mejora_azar, 1), "%)",
          " cuadricula", round(costo_cuadricula_terreno), "(mejora", round(mejora_cuadricula, 1), "%)")

    graficar_acomodo(mejor_posicion_terreno, importancia_terreno, "Terreno: " + nombres_terrenos[t],
                     archivos_terrenos[t])

plt.show()
