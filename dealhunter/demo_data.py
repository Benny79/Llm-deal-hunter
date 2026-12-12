"""Made-up listings in eBay's response shape, for --demo and the tests."""


def _item(i, title, price, ship=0, fb="99.6", score=2400, country="US", cond="Used",
          buying=("FIXED_PRICE", "BEST_OFFER"), user="demo_seller"):
    return {
        "itemId": f"v1|{1000 + i}|0", "title": title, "condition": cond,
        "price": {"value": str(price), "currency": "USD"},
        "shippingOptions": [{"shippingCost": {"value": str(ship), "currency": "USD"}}],
        "seller": {"username": user, "feedbackPercentage": fb, "feedbackScore": score},
        "itemLocation": {"country": country},
        "buyingOptions": list(buying),
        "itemWebUrl": f"https://www.ebay.com/itm/{1000 + i}",
        "itemEndDate": "2026-12-14T18:00:00.000Z",
        "image": {"imageUrl": "demo:part" if any(w in title.lower() for w in ("cable", "fan kit", "radeon"))
                  else "demo:gpu" if "tesla" in title.lower() else "demo:pc"},
    }


ITEMS = [
    _item(1, "NVIDIA Tesla P40 24GB GDDR5 PCI-E GPU Accelerator Card tested", 279, 0),
    _item(2, "Tesla P40 24GB with blower fan fitted", 345, 12.5),
    _item(3, "Tesla P40 24GB GPU Dell KM3C2", 455, 0),
    _item(4, "Tesla P40 24GB for parts not working", 120, 0),
    _item(5, "NVIDIA Tesla P4 8GB low profile", 90, 0),
    _item(6, "Tesla P40 24GB card", 250, 30, fb="94.0", user="sketchy_seller"),
    _item(7, "Tesla P40 GPU", 260, 0, country="CN"),
    _item(8, "HP Z440 Workstation Xeon E5-2680 v4 64GB DDR4 RAM 512GB SSD Quadro", 489, 0,
          cond="Refurbished"),
    _item(9, "HP Z440 Workstation E5-1620 v4 16GB RAM", 299, 40),
    _item(10, "Dell Precision T7810 Dual Xeon E5-2690 v3 128GB RAM 1TB SSD", 679, 0),
    _item(11, "HP Z640 Workstation dual Xeon no RAM no HDD", 249, 35, buying=("AUCTION",)),
    _item(12, "Dell Precision T7820 Gold 6130 64GB ECC 950W PSU", 760, 0),
    _item(13, "Dual PCIe 6+2 Pin Female to CPU EPS 8 Pin Male Power Cable for Tesla P40 K80 M40 New", 9.5, 3),
    _item(14, "Tesla P40 cooling fan blower shroud kit 3D printed duct with fan", 24, 5),
    _item(15, "ATI Radeon HD 5450 1GB PCIe graphics card VGA DVI HDMI", 12, 4),
    _item(16, "Tesla P40 cooling fan kit for parts", 8, 0),
    _item(17, "NVIDIA Tesla M40 24GB GDDR5 GPU accelerator tested", 189, 20),
    _item(18, "NVIDIA Tesla M40 12GB GPU", 60, 10),
    _item(19, "NVIDIA Tesla P100 16GB PCIe HBM2 GPU", 130, 15),
    _item(20, "Dell Tesla P100 SXM2 16GB 300W GPU C4140 only", 99, 0),
]
