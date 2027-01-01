# Coarse or uneven parts in a finer, calmer net

`tools/round_part.py CASE_play.json PARTS.json OUT_FOLDER TAG` gives chosen parts of a **finished** person (rim of an ear, corner of the jaw, underside of the
chin, knee, wrist) a finer net and, where asked, evens them. It writes a new package, a new playable form and a new play case; nothing is overwritten.
Run it after `tools/build_runtime.py` and before `tools/add_life.py`.

| Option of a part | What it does |
| --- | --- |
| (none) or `round: true` | Loop's step: every triangle becomes four and the points go where the rounded surface lies. For thin rims whose outline is a polygon |
| `finer_m` | divides until no edge is longer, **without leaving the surface**, then turns edges over until the triangles are well shaped (never across a seam of the picture) |
| `even_m` | evens like a thin elastic plate measured on the surface: waves shorter than this go, the form stays |
| `most_m` | limit for the way across the surface (default 2 mm); reported, never silently exceeded |
| `both_sides` | also on the other side of the body (default yes) |

A part is a box (`low`, `high`), everything within a distance of a line (`line`, `within_m`), or several of these taken as one (`any`). Around a part nothing
changes. The places are model data and stay private; the code knows no person.

## What goes along

* **Picture coordinates, colours, seams**: kept per corner; a turned edge never crosses a seam.
* **Light directions**: at the border of a part the finer net still lies in the flat triangles of the old one. Light taken from the surface would show those
  facets as an edge, so it goes over from the old directions to the new ones across 10 mm (`rounding.light`).
* **Movement** (`rounding.carried`): a new point can hang on four bones only. Near a joint its neighbours hang on different ones, each with movement shapes
  that belong to its own bones, and the mean of those shapes is wrong for the mean point: on a wrist such points stood out of the skin by up to 8.4 mm,
  like splinters. So every point that leaves the old surface by more than 0.01 mm in any moment of the clip gets shapes of its own, by least squares over all
  moments and for the bones it really has; what the evening moved turns along with the skin. On the same wrist at most 0.01 mm remain.

## Ways that did not work, and why

* Evening heights only: two needle triangles turned over (75 degrees between neighbours).
* The plate calculated on needle triangles: points were dragged up to 4.5 mm sideways and made a new fold. It is now calculated on well-shaped triangles.
* Leaving the needles in: triangles 0.08 mm high turned over by 160 degrees with a shift of a tenth of a millimetre. Their edges are turned over first.

## A piece with its own light

A hair cap ends on the scalp. Lit by its own rim it shows a line there. A piece whose record says `own_light` keeps the light directions it brings (the rim
takes those of the skin under it) and turns them with the bone it hangs on (`runtime.rest_light`).

## Limits

The tool works on the standing form and on **one clip**: the shapes are fitted to the moments of the clip that the playable form was made for. A further exercise
of the same person is built on the finer person, not the other way round (docs/SHARED_MODEL.md). It is for flaws of the net and of the surface, not for wrong
anatomy: `most_m` keeps the way small, and the full check (`tools/verify.py`) is run again afterwards with unchanged limits.
