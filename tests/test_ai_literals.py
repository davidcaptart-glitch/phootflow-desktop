"""Los datos literales de un encargo (ai_system.literals): qué se saca de lo que escribe la persona y cuándo está en el
diseño. Frases inventadas, ninguna del examen."""
import unittest

from ai_system import literals as L


def kinds(text):
    return {(x.kind, x.keys) for x in L.extract(text)}


class Extract(unittest.TestCase):
    def test_prices_times_dates_phones_webs(self):
        k = kinds("Un cartel para la feria de Villaroca el sábado 21, de 17:30 a 20:00, entrada 3,50 € y niños "
                  "gratis. Info en 611 222 333 o feriavillaroca.es")
        for want in (("price", ("3,50",)), ("time", ("17:30",)), ("time", ("20:00",)), ("date", ("21",)),
                     ("phone", ("611222333",)), ("web", ("feriavillaroca.es",)), ("name", ("villaroca",))):
            self.assertIn(want, k)

    def test_quotes_and_names(self):
        k = kinds("Una tarjeta para Marta Gil y Javi: «Nos vamos a vivir juntos». Es el 4 de abril.")
        self.assertIn(("quote", ("nos", "vamos", "vivir", "juntos")), k)
        self.assertIn(("date", ("4", "abril")), k)
        self.assertIn(("name", ("marta", "gil", "javi")), k)

    def test_list_after_colon_keeps_each_part_and_its_data(self):
        k = kinds("Un post con la carta de helados: vainilla 2 €, pistacho 3,50 €, turrón 3 €.")
        self.assertIn(("item", ("pistacho",)), k)
        self.assertIn(("price", ("3,50",)), k)
        k = kinds("Tarjeta de visita: Pedro Lara, carpintero, 622 333 444.")
        self.assertIn(("phone", ("622333444",)), k)              # un teléfono de la lista, por sus cifras

    def test_what_is_not_data(self):
        self.assertEqual(L.extract("Quiero un cartel A3 vertical para Instagram."), [])
        self.assertNotIn("40", {x.keys[0] for x in L.extract("Una lámina de 30 x 40 con flores")})
        self.assertNotIn(("item", ("story", "instagram", "fecha")),
                         kinds("Para el torneo del 9: un cartel con la hora y una story de Instagram con la fecha, ya."))
        self.assertEqual(L.extract("Necesito algo bonito para la tienda."), [])


class Missing(unittest.TestCase):
    def test_written_another_way_still_counts(self):
        lits = L.extract("Feria el sábado 21 a las 7 de la tarde, entrada 3,50 euros, teléfono 611 222 333.")
        self.assertEqual(L.missing(lits, ["FERIA · Sábado 21", "19:00 h", "Entrada 3.50 €", "611 22 23 33"]), [])

    def test_what_is_left_out(self):
        lits = L.extract("Un flyer para el taller de Lola Pino, el 4 de abril, 45 euros.")
        left = {x.kind for x in L.missing(lits, ["Taller de cerámica", "4 de abril"])}
        self.assertEqual(left, {"name", "price"})

    def test_a_number_is_not_found_inside_another(self):
        lits = L.extract("Abrimos el día 9.")
        self.assertTrue(L.missing(lits, ["Abrimos el 19"]))
        self.assertFalse(L.missing(lits, ["Abrimos el 9 de mayo"]))

    def test_long_quote_can_be_split(self):
        q = "Este sábado celebramos veinte años del taller con música, juegos, comida casera y regalos para todos"
        lits = L.extract(f"Pon este texto: «{q}»")
        self.assertFalse(L.missing(lits, ["Este sábado celebramos veinte años del taller", "música, juegos y regalos para todos"]))


if __name__ == "__main__":
    unittest.main()
