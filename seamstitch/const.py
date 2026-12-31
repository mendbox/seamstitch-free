# SPDX-License-Identifier: GPL-3.0-or-later
NAME = "SeamStitch"
FREE_NAME = "SeamStitch Lite"
STORE_URL = "https://superhivemarket.com/products/seamstitch"  # check the slug when the product is listed
# the offer in the popup of the free edition. Create the coupon on Superhive before a release
COUPON = "SSLITE50"  # empty hides the offer
OFFER_ENDS = (2027, 2, 1)  # the offer hides itself from this day on
OFFER_LAST_DAY = "January 31, 2027"
UPSELL = True  # False in the build for stores that do not allow advertising inside an upload
ONLY_LINK = ""  # set in the builds for Getly: its uploads may link to our Getly store and nowhere else
ATTR = "seamstitch_"
ORDER = "_o"  # after the edge attribute: the vertex numbers that give each seam its direction
# (id, label, paid). The order is stored in .blend files: append only.
TYPES = (("STRAIGHT", "Straight", False), ("ZIGZAG", "Zigzag", False), ("DOUBLE", "Double Row", True),
         ("CROSS", "Cross", True), ("WHIP", "Whipstitch", True), ("BLANKET", "Blanket", True), ("TRIPLE", "Triple Row", True),
         ("V", "V Stitch", True), ("HERRINGBONE", "Herringbone", True), ("BOXX", "Box X", True),
         ("OVERLOCK", "Overlock", True), ("FLATLOCK", "Flatlock", True))
CONTINUOUS = {"ZIGZAG", "BLANKET", "HERRINGBONE", "OVERLOCK", "FLATLOCK"}  # stretched to the real spacing
MAX_STITCHES = 50000  # per set: a tiny Spacing on a large model is raised so that Blender does not freeze
