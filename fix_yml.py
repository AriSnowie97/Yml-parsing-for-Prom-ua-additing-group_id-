import requests
from lxml import etree
from datetime import datetime

def escape_xml(text: str) -> str:
    return (text or "").replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")

def params_to_dict(params):
    result = {}
    for p in params:
        name = p.get("name", "Характеристика")
        value = (p.text or "").strip()
        result[name] = value
    return result

def dicts_equal(d1, d2):
    return d1 == d2

def convert_yml_to_prom_format(source_url, output_file="prom_ready_fixed.yml"):
    response = requests.get(source_url)
    response.raise_for_status()

    parser = etree.XMLParser(recover=True)
    original_tree = etree.fromstring(response.content, parser=parser)
    source_shop = original_tree.find("shop")

    yml_root = etree.Element("yml_catalog", date=datetime.now().strftime("%Y-%m-%d %H:%M"))
    shop = etree.SubElement(yml_root, "shop")

    for tag in ["name", "company", "url"]:
        el = source_shop.find(tag)
        if el is not None and el.text:
            etree.SubElement(shop, tag).text = el.text.strip()

    currencies_tag = source_shop.find("currencies")
    if currencies_tag is not None:
        currencies = etree.SubElement(shop, "currencies")
        for currency in currencies_tag.findall("currency"):
            currencies.append(currency)

    categories_tag = source_shop.find("categories")
    if categories_tag is not None:
        categories = etree.SubElement(shop, "categories")
        for category in categories_tag.findall("category"):
            categories.append(category)

    offers_source = source_shop.find("offers")
    if offers_source is None:
        print("⚠️ Не найден <offers> в исходном файле!")
        return

    offers_target = etree.SubElement(shop, "offers")
    offer_list = offers_source.findall("offer")
    print(f"🔍 Найдено товаров: {len(offer_list)}")

    used_ids = set()
    skipped_price_count = 0
    skipped_id_count = 0

    model_groups = {}
    id_to_offer = {}

    for i, offer in enumerate(offer_list, 1):
        offer_id = offer.get("id", f"no_id_{i}").strip()
        model = (offer.findtext("model") or "").strip()

        if not model:
            continue

        if offer_id in used_ids:
            skipped_id_count += 1
            continue
        used_ids.add(offer_id)

        if model not in model_groups:
            model_groups[model] = []
        model_groups[model].append(offer)
        id_to_offer[offer_id] = offer

    for model, group in model_groups.items():
        group_id = group[0].get("id")

        all_params = {}
        seen_variants = []
        processed_offers = []

        for offer in group:
            offer_id = offer.get("id")
            curr_params = params_to_dict(offer.findall("param"))

            if offer_id != group_id:
                if any(dicts_equal(curr_params, p) for p in seen_variants):
                    print(f"⚠️ Пропущен дубликат варианта ID: {offer_id}")
                    continue
                seen_variants.append(curr_params)

            price_raw = offer.findtext("price") or offer.findtext("cost") or "0"
            price_str = str(price_raw).strip().replace(",", ".")
            try:
                price = float(price_str)
                if price < 0.01 or price > 99999999999999:
                    raise ValueError()
            except ValueError:
                print(f"❌ Пропущен товар с недопустимой ценой: ID={offer_id} → '{price_raw}'")
                skipped_price_count += 1
                continue

            new_offer = etree.SubElement(offers_target, "offer", id=offer_id, available=offer.get("available", "true"))
            etree.SubElement(new_offer, "group_id").text = group_id

            for tag in ["url", "price", "currencyId", "categoryId", "vendor"]:
                val = offer.findtext(tag)
                if val:
                    etree.SubElement(new_offer, tag).text = val.strip()

            for pic in offer.findall("picture"):
                if pic.text:
                    etree.SubElement(new_offer, "picture").text = pic.text.strip()

            name = offer.findtext("name") or offer.findtext("model") or "Без названия"
            etree.SubElement(new_offer, "name").text = escape_xml(name)

            desc = offer.findtext("description")
            if desc:
                etree.SubElement(new_offer, "description").text = etree.CDATA(desc.strip())

            all_params.update(curr_params)

            processed_offers.append({
                "id": offer_id,
                "original": offer,
                "new_offer": new_offer,
                "params": curr_params,
                "is_main": offer_id == group_id
            })

        for item in processed_offers:
            for pname, pval in (all_params if item["is_main"] else item["params"]).items():
                etree.SubElement(item["new_offer"], "param", name=pname).text = escape_xml(pval)

    print(f"\n⚠️ Пропущено товаров с недопустимой ценой: {skipped_price_count}")
    print(f"⚠️ Пропущено товаров с дублирующимся ID: {skipped_id_count}")

    tree = etree.ElementTree(yml_root)
    tree.write(output_file, encoding="utf-8", xml_declaration=True, pretty_print=True)
    print(f"\n🎉 Готово! Сохранён файл: {output_file}")

if __name__ == "__main__":
    convert_yml_to_prom_format(
        "https://crocs.1b.app/media/export/4.xml",  # ССЫЛКА НА ИСХОДНЫЙ YML
        "prom_ready_fixed.yml"                     # ИМЯ ФАЙЛА ВЫВОДА
    )
