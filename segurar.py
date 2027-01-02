"""Segura (deixa privado e tira o agendamento) videos do YouTube que AINDA NAO ficaram publicos. 02/01/2027.
Nunca mexe em video publico (Edson 02/01: "nao apague pq agora nao adianta"). Nada e apagado: para soltar de novo,
rode com --soltar e um horario (publishAt) ou publique no Studio.
Uso: python segurar.py --canal @handle --ids id1,id2 [--soltar 2027-01-03T12:00:00Z]"""
import argparse, json
import robo


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--canal", required=True)
    ap.add_argument("--ids", required=True)
    ap.add_argument("--soltar", default="", help="publishAt ISO para voltar a agendar (vazio = segurar)")
    a = ap.parse_args()
    yt = robo.youtube(a.canal)
    ids = [x.strip() for x in a.ids.split(",") if x.strip()]
    res = {}
    for i in range(0, len(ids), 50):
        r = yt.videos().list(part="status,snippet", id=",".join(ids[i:i + 50])).execute()
        for v in r.get("items", []):
            st = v["status"]
            vid, tit = v["id"], v["snippet"]["title"][:70]
            if st.get("privacyStatus") == "public":
                res[vid] = "ja publico, nao mexi"
            else:
                novo = {"privacyStatus": "private", "selfDeclaredMadeForKids": st.get("selfDeclaredMadeForKids", False)}
                if a.soltar:
                    novo["publishAt"] = a.soltar
                yt.videos().update(part="status", body={"id": vid, "status": novo}).execute()
                res[vid] = ("reagendado " + a.soltar) if a.soltar else "segurado (privado, sem agendamento)"
            print(vid, res[vid], "|", tit, flush=True)
    for vid in ids:
        if vid not in res:
            print(vid, "nao encontrado neste canal", flush=True)


if __name__ == "__main__":
    main()
