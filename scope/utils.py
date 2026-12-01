from math import asin, cos, radians, sin, sqrt


def distancia_haversine_metros(latitude_a, longitude_a, latitude_b, longitude_b):
    raio_terra_metros = 6_371_000
    lat_a, lat_b = radians(latitude_a), radians(latitude_b)
    diferenca_lat = radians(latitude_b - latitude_a)
    diferenca_lon = radians(longitude_b - longitude_a)
    calculo = (
        sin(diferenca_lat / 2) ** 2
        + cos(lat_a) * cos(lat_b) * sin(diferenca_lon / 2) ** 2
    )
    return 2 * raio_terra_metros * asin(sqrt(calculo))
