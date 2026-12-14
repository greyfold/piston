// Généré par plateformes/web/outils/exporter_profil.py depuis src/jobsearch/profil.py : ne pas modifier à la main.
export default {
 "etapes": [
  {
   "id": "identite",
   "titre": "Identité",
   "resume": "Nom, adresse, téléphone, e-mail et liens.",
   "intro": "Ce qui figure en tête de tes CV et de tes lettres ; chiffré dans ton navigateur, le serveur ne le lit jamais.",
   "champs": [
    {
     "cle": "identite.civilite",
     "libelle": "Civilité",
     "type": "choix",
     "aide": "Accorde les intitulés de poste de tes CV et tes lettres (« Cheffe de projet », « Chef de projet » ; Mx : forme neutre) : l'IA ne reçoit que la forme à employer. Reprise aussi dans les listes « Civilité » des formulaires qui la proposent.",
     "choix": [
      "Madame",
      "Monsieur",
      "Mx"
     ],
     "vide": "Ne pas préciser"
    },
    {
     "cle": "identite.prenom",
     "libelle": "Prénom",
     "type": "texte",
     "requis": true,
     "vide": "—"
    },
    {
     "cle": "identite.nom",
     "libelle": "Nom",
     "type": "texte",
     "requis": true,
     "vide": "—"
    },
    {
     "cle": "identite.adresse",
     "libelle": "Rue et numéro",
     "type": "texte",
     "vide": "—"
    },
    {
     "cle": "identite.npa",
     "libelle": "NPA",
     "type": "texte",
     "vide": "—"
    },
    {
     "cle": "identite.ville",
     "libelle": "Localité",
     "type": "texte",
     "requis": true,
     "aide": "Aussi la ville en tête des lettres.",
     "vide": "—"
    },
    {
     "cle": "identite.pays",
     "libelle": "Pays",
     "type": "choix",
     "choix": [
      "Suisse",
      "France"
     ],
     "vide": "—"
    },
    {
     "cle": "identite.telephone",
     "libelle": "Téléphone",
     "type": "tel",
     "aide": "Choisis l'indicatif, puis tape le numéro : il se met en forme tout seul.",
     "vide": "—"
    },
    {
     "cle": "identite.email",
     "libelle": "E-mail",
     "type": "email",
     "requis": true,
     "vide": "—"
    },
    {
     "cle": "identite.site",
     "libelle": "Site web",
     "type": "url",
     "prefixe": "https://",
     "vide": "—"
    },
    {
     "cle": "identite.linkedin",
     "libelle": "Profil LinkedIn",
     "type": "url",
     "aide": "La fin de l'adresse de ton profil ; tu peux aussi coller l'adresse entière.",
     "prefixe": "https://www.linkedin.com/in/",
     "vide": "—"
    }
   ]
  },
  {
   "id": "recherche",
   "titre": "Recherche",
   "resume": "Niveau visé, cantons, postes recherchés et entreprises visées.",
   "intro": "Ce que la recherche d'annonces cherche, et ce que le pré-tri écarte d'office.",
   "champs": [
    {
     "cle": "recherche.niveau",
     "libelle": "Niveau visé",
     "type": "choix",
     "aide": "Repris dans la consigne de notation de l'IA.",
     "choix": [
      "Junior",
      "Confirmé",
      "Senior",
      "Cadre",
      "Direction"
     ],
     "vide": "Non précisé",
     "large": true
    },
    {
     "cle": "recherche.cantons",
     "libelle": "Cantons",
     "type": "cantons",
     "requis": true,
     "aide": "Chaque site d'emploi cherche dans ces cantons ; une annonce hors de ces cantons est écartée.",
     "vide": "—"
    },
    {
     "cle": "recherche.postes",
     "libelle": "Postes recherchés",
     "type": "postes",
     "requis": true,
     "aide": "Un poste par ligne, avec les autres intitulés sous lesquels il est publié. Chaque intitulé est cherché sur chaque site d'emploi ; une annonce dont le titre ne contient aucun de leurs mots est écartée.",
     "vide": "—"
    },
    {
     "cle": "recherche.entreprises",
     "libelle": "Entreprises visées",
     "type": "liste",
     "aide": "Une entreprise par champ : chacune ajoute une recherche à son nom.",
     "exemple": "Nom de l'entreprise",
     "vide": "—"
    }
   ]
  },
  {
   "id": "pretri",
   "titre": "Pré-tri",
   "resume": "Les annonces et les intitulés écartés d'office, avant toute note.",
   "intro": "Ce que le pré-tri écarte d'office, avant toute note. Une case décochée désactive la règle : les annonces qu'elle écartait restent à trier.",
   "champs": [
    {
     "cle": "exclusions.regles",
     "libelle": "Annonces écartées d'office",
     "type": "regles",
     "aide": "« limite » : écartée, à revoir dans Offres pour vérifier le filtre.",
     "vide": "—"
    },
    {
     "cle": "exclusions.mots_titre",
     "libelle": "Autres intitulés à écarter",
     "type": "liste_choix",
     "aide": "Un intitulé qui contient un de ces mots est écarté comme métier exclu. Décoche un mot pour le retirer.",
     "exemple": "ajouter des mots, séparés par des virgules",
     "vide": "—",
     "virgules": true
    }
   ]
  },
  {
   "id": "criteres",
   "titre": "Critères",
   "resume": "Ce qui est non négociable, ce que tu veux faire et tes angles de candidature.",
   "intro": "Ce que l'IA vérifie en notant chaque annonce ; laisse vide ce qui t'est égal. Une annonce qui viole clairement un critère est notée 40 au plus. Aucun montant de salaire ici.",
   "champs": [
    {
     "cle": "evaluation.criteres",
     "libelle": "Critères non négociables",
     "type": "criteres",
     "requis": true,
     "vide": "—"
    },
    {
     "cle": "evaluation.activites",
     "libelle": "Activités qui doivent occuper l'essentiel du temps",
     "type": "liste_choix",
     "exemple": "ajouter des activités, séparées par des virgules",
     "vide": "—",
     "virgules": true,
     "section": "Ce qui rend un poste intéressant"
    },
    {
     "cle": "evaluation.interet",
     "libelle": "En quelques mots",
     "type": "texte",
     "exemple": "un produit utile, de l'autonomie…",
     "vide": "—",
     "large": true
    },
    {
     "cle": "evaluation.angles",
     "libelle": "Angles de candidature",
     "type": "liste_choix",
     "aide": "Les façons de te présenter : l'IA en propose une par annonce.",
     "exemple": "ajouter un angle",
     "vide": "—",
     "section": "Pour te présenter"
    }
   ]
  },
  {
   "id": "formation",
   "titre": "Formation",
   "resume": "Tes diplômes, tels qu'ils figurent dans chaque CV.",
   "intro": "Tes diplômes, tels qu'ils figureront dans chaque CV.",
   "champs": [
    {
     "cle": "dossier.formations",
     "libelle": "Diplômes obtenus",
     "type": "lignes",
     "aide": "Une ligne par diplôme : son titre, l'établissement qui l'a délivré et l'année où tu l'as obtenu (AAAA, ou MM.AAAA). Laisse l'année vide pour une formation en cours.",
     "vide": "—",
     "colonnes": [
      {
       "cle": "titre",
       "libelle": "Diplôme",
       "exemple": "Bachelor en informatique de gestion"
      },
      {
       "cle": "etablissement",
       "libelle": "Établissement",
       "exemple": "Haute école de gestion"
      },
      {
       "cle": "date",
       "libelle": "Obtenu en",
       "exemple": "AAAA"
      }
     ]
    }
   ]
  },
  {
   "id": "certifications",
   "titre": "Certifications",
   "resume": "Tes certifications, telles qu'elles figurent dans chaque CV.",
   "intro": "Tes certifications, telles qu'elles figureront dans chaque CV.",
   "champs": [
    {
     "cle": "dossier.certifications",
     "libelle": "Certifications obtenues",
     "type": "lignes",
     "aide": "Une ligne par certification : son titre, l'organisme qui l'a délivrée et le mois où tu l'as obtenue (MM.AAAA, ou l'année seule).",
     "vide": "—",
     "colonnes": [
      {
       "cle": "titre",
       "libelle": "Titre de la certification",
       "exemple": "Certified Data Professional"
      },
      {
       "cle": "organisme",
       "libelle": "Organisme",
       "exemple": "The Analytics Institute"
      },
      {
       "cle": "date",
       "libelle": "Obtenue en",
       "exemple": "MM.AAAA"
      }
     ]
    }
   ]
  },
  {
   "id": "langues",
   "titre": "Langues",
   "resume": "Les langues que tu parles et ton niveau.",
   "intro": "Les langues que tu parles et ton niveau, tels qu'ils figureront dans chaque CV.",
   "champs": [
    {
     "cle": "dossier.langues",
     "libelle": "Langues parlées",
     "type": "lignes",
     "aide": "Le niveau est ton estimation, sur l'échelle européenne : pas besoin d'un certificat pour le choisir. Si un diplôme ou un test l'atteste, indique-le.",
     "vide": "—",
     "colonnes": [
      {
       "cle": "langue",
       "libelle": "Langue",
       "exemple": "Choisir une langue",
       "choix": [
        "Afrikaans",
        "Albanais",
        "Allemand",
        "Amharique",
        "Anglais",
        "Arabe",
        "Arménien",
        "Azéri",
        "Basque",
        "Bengali",
        "Biélorusse",
        "Birman",
        "Bosniaque",
        "Breton",
        "Bulgare",
        "Cantonais",
        "Catalan",
        "Chinois (mandarin)",
        "Cinghalais",
        "Coréen",
        "Corse",
        "Créole haïtien",
        "Croate",
        "Danois",
        "Dari",
        "Espagnol",
        "Espéranto",
        "Estonien",
        "Finnois",
        "Français",
        "Galicien",
        "Gallois",
        "Géorgien",
        "Grec",
        "Gujarati",
        "Haoussa",
        "Hébreu",
        "Hindi",
        "Hongrois",
        "Igbo",
        "Indonésien",
        "Irlandais",
        "Islandais",
        "Italien",
        "Japonais",
        "Kazakh",
        "Khmer",
        "Kinyarwanda",
        "Kirghize",
        "Kurde",
        "Langue des signes",
        "Laotien",
        "Latin",
        "Letton",
        "Lingala",
        "Lituanien",
        "Luxembourgeois",
        "Macédonien",
        "Malais",
        "Malayalam",
        "Malgache",
        "Maltais",
        "Marathi",
        "Mongol",
        "Monténégrin",
        "Néerlandais",
        "Népalais",
        "Norvégien",
        "Occitan",
        "Ourdou",
        "Ouzbek",
        "Pachto",
        "Pendjabi",
        "Persan",
        "Peul",
        "Polonais",
        "Portugais",
        "Romanche",
        "Roumain",
        "Russe",
        "Serbe",
        "Slovaque",
        "Slovène",
        "Somali",
        "Suédois",
        "Suisse allemand",
        "Swahili",
        "Tadjik",
        "Tagalog",
        "Tamoul",
        "Tchèque",
        "Télougou",
        "Thaï",
        "Tibétain",
        "Tigrigna",
        "Turc",
        "Turkmène",
        "Ukrainien",
        "Vietnamien",
        "Wolof",
        "Yiddish",
        "Yoruba",
        "Zoulou"
       ],
       "recherche": true
      },
      {
       "cle": "niveau",
       "libelle": "Niveau",
       "exemple": "Choisir un niveau",
       "choix": [
        "Langue maternelle",
        "Bilingue",
        "Maîtrise (C2)",
        "Courant (C1)",
        "Avancé (B2)",
        "Intermédiaire (B1)",
        "Élémentaire (A2)",
        "Débutant (A1)"
       ]
      },
      {
       "cle": "attestation",
       "libelle": "Attesté par (facultatif)",
       "exemple": "Cambridge C1 Advanced, 2022"
      }
     ]
    }
   ]
  },
  {
   "id": "objectifs",
   "titre": "Objectifs de postulation",
   "resume": "Le rythme à tenir, par semaine ou par mois.",
   "intro": "Le rythme de postulation à tenir, par semaine, par mois, ou les deux ; vide : pas de suivi.",
   "champs": [
    {
     "cle": "objectifs.semaine_min",
     "libelle": "Objectif par semaine",
     "type": "nombre",
     "aide": "Nombre de postulations, du lundi au dimanche. Facultatif : vide, pas d'objectif.",
     "vide": "—"
    },
    {
     "cle": "objectifs.mois_min",
     "libelle": "Objectif par mois",
     "type": "nombre",
     "aide": "Nombre de postulations dans le mois civil. Facultatif : vide, pas d'objectif.",
     "vide": "—"
    }
   ]
  }
 ],
 "criteres": [
  {
   "cle": "trajet",
   "libelle": "Trajet au plus, porte à porte",
   "type": "un",
   "vide": "Peu importe",
   "choix": [
    [
     "30",
     "30 minutes"
    ],
    [
     "45",
     "45 minutes"
    ],
    [
     "60",
     "1 heure"
    ],
    [
     "90",
     "1 h 30"
    ]
   ],
   "section": "Conditions de travail"
  },
  {
   "cle": "trajet_depuis",
   "libelle": "Trajet depuis",
   "type": "texte",
   "exemple": "ta localité"
  },
  {
   "cle": "teletravail",
   "libelle": "Télétravail, au moins",
   "type": "un",
   "vide": "Pas d'exigence",
   "choix": [
    [
     "1",
     "1 jour par semaine"
    ],
    [
     "2",
     "2 jours par semaine"
    ],
    [
     "3",
     "3 jours par semaine"
    ],
    [
     "5",
     "Entièrement à distance"
    ]
   ]
  },
  {
   "cle": "taux_min",
   "libelle": "Taux d'activité, au moins (%)",
   "type": "nombre",
   "exemple": "80",
   "aide": "Sous 100 %, le pré-tri garde aussi les annonces à temps partiel."
  },
  {
   "cle": "taux_max",
   "libelle": "Taux d'activité, au plus (%)",
   "type": "nombre",
   "exemple": "100"
  },
  {
   "cle": "heures_max",
   "libelle": "Heures par semaine, au plus",
   "type": "nombre",
   "exemple": "42"
  },
  {
   "cle": "vacances_min",
   "libelle": "Semaines de vacances, au moins",
   "type": "nombre",
   "exemple": "5"
  },
  {
   "cle": "deplacements",
   "libelle": "Déplacements",
   "type": "un",
   "vide": "Peu importe",
   "choix": [
    [
     "non",
     "Pas de déplacements"
    ],
    [
     "occasionnels",
     "Déplacements occasionnels"
    ]
   ]
  },
  {
   "cle": "contrats",
   "libelle": "Formes de contrat acceptées",
   "type": "plusieurs",
   "choix": [
    [
     "cdi",
     "CDI, durée indéterminée"
    ],
    [
     "cdd-2ans",
     "CDD de 2 ans ou plus"
    ],
    [
     "cdd-long",
     "CDD de 12 à 24 mois"
    ],
    [
     "cdd-moyen",
     "CDD de 6 à 12 mois"
    ],
    [
     "cdd-court",
     "CDD de moins de 6 mois"
    ],
    [
     "cdd-cdi",
     "CDD pouvant déboucher sur un CDI"
    ],
    [
     "remplacement",
     "Remplacement (congé maternité, longue absence)"
    ],
    [
     "mission",
     "Mission ou intérim"
    ],
    [
     "freelance",
     "Freelance ou mandat"
    ]
   ],
   "section": "Le poste",
   "aide": "Aucune ou toutes cochées : pas de critère. Sans CDD ni mission, le pré-tri les écarte d'office."
  },
  {
   "cle": "langues",
   "libelle": "Langues de travail",
   "type": "plusieurs",
   "choix": [
    [
     "français",
     "Français"
    ],
    [
     "anglais",
     "Anglais"
    ],
    [
     "allemand",
     "Allemand"
    ],
    [
     "italien",
     "Italien"
    ]
   ],
   "aide": "Sans l'allemand, le pré-tri écarte les annonces en allemand."
  },
  {
   "cle": "encadrement",
   "libelle": "Encadrement",
   "type": "un",
   "vide": "Peu importe",
   "choix": [
    [
     "non",
     "Pas d'équipe à encadrer"
    ],
    [
     "oui",
     "Une équipe à encadrer"
    ]
   ]
  },
  {
   "cle": "organisations",
   "libelle": "Types d'organisation",
   "type": "plusieurs",
   "choix": [
    [
     "start-up",
     "Start-up"
    ],
    [
     "PME",
     "PME"
    ],
    [
     "grande entreprise",
     "Grande entreprise"
    ],
    [
     "secteur public",
     "Secteur public"
    ],
    [
     "ONG ou associatif",
     "ONG ou associatif"
    ]
   ],
   "aide": "Aucun ou tous cochés : peu importe."
  },
  {
   "cle": "secteurs_exclus",
   "libelle": "Secteurs exclus",
   "type": "liste",
   "virgules": true,
   "exemple": "ajouter des secteurs, séparés par des virgules"
  },
  {
   "cle": "a_eviter",
   "libelle": "À éviter",
   "type": "texte",
   "exemple": "trop de réunions, un management distant…",
   "section": "À éviter, et le reste"
  },
  {
   "cle": "autres",
   "libelle": "Autres critères",
   "type": "liste",
   "exemple": "ajouter un critère ; une précision facultative après « : »"
  }
 ],
 "cantons": [
  [
   "AR",
   "Appenzell Rhodes-Extérieures"
  ],
  [
   "AI",
   "Appenzell Rhodes-Intérieures"
  ],
  [
   "AG",
   "Argovie"
  ],
  [
   "BE",
   "Berne"
  ],
  [
   "BL",
   "Bâle-Campagne"
  ],
  [
   "BS",
   "Bâle-Ville"
  ],
  [
   "FR",
   "Fribourg"
  ],
  [
   "GE",
   "Genève"
  ],
  [
   "GL",
   "Glaris"
  ],
  [
   "GR",
   "Grisons"
  ],
  [
   "JU",
   "Jura"
  ],
  [
   "LU",
   "Lucerne"
  ],
  [
   "NE",
   "Neuchâtel"
  ],
  [
   "NW",
   "Nidwald"
  ],
  [
   "OW",
   "Obwald"
  ],
  [
   "SG",
   "Saint-Gall"
  ],
  [
   "SH",
   "Schaffhouse"
  ],
  [
   "SZ",
   "Schwytz"
  ],
  [
   "SO",
   "Soleure"
  ],
  [
   "TI",
   "Tessin"
  ],
  [
   "TG",
   "Thurgovie"
  ],
  [
   "UR",
   "Uri"
  ],
  [
   "VS",
   "Valais"
  ],
  [
   "VD",
   "Vaud"
  ],
  [
   "ZG",
   "Zoug"
  ],
  [
   "ZH",
   "Zurich"
  ]
 ],
 "indicatifs": {
  "AD": "376",
  "AE": "971",
  "AF": "93",
  "AG": "1",
  "AI": "1",
  "AL": "355",
  "AM": "374",
  "AO": "244",
  "AR": "54",
  "AS": "1",
  "AT": "43",
  "AU": "61",
  "AW": "297",
  "AZ": "994",
  "BA": "387",
  "BB": "1",
  "BD": "880",
  "BE": "32",
  "BF": "226",
  "BG": "359",
  "BH": "973",
  "BI": "257",
  "BJ": "229",
  "BL": "590",
  "BM": "1",
  "BN": "673",
  "BO": "591",
  "BR": "55",
  "BS": "1",
  "BT": "975",
  "BW": "267",
  "BY": "375",
  "BZ": "501",
  "CA": "1",
  "CD": "243",
  "CF": "236",
  "CG": "242",
  "CH": "41",
  "CI": "225",
  "CK": "682",
  "CL": "56",
  "CM": "237",
  "CN": "86",
  "CO": "57",
  "CR": "506",
  "CU": "53",
  "CV": "238",
  "CW": "599",
  "CY": "357",
  "CZ": "420",
  "DE": "49",
  "DJ": "253",
  "DK": "45",
  "DM": "1",
  "DO": "1",
  "DZ": "213",
  "EC": "593",
  "EE": "372",
  "EG": "20",
  "ER": "291",
  "ES": "34",
  "ET": "251",
  "FI": "358",
  "FJ": "679",
  "FK": "500",
  "FM": "691",
  "FO": "298",
  "FR": "33",
  "GA": "241",
  "GB": "44",
  "GD": "1",
  "GE": "995",
  "GF": "594",
  "GG": "44",
  "GH": "233",
  "GI": "350",
  "GL": "299",
  "GM": "220",
  "GN": "224",
  "GP": "590",
  "GQ": "240",
  "GR": "30",
  "GT": "502",
  "GU": "1",
  "GW": "245",
  "GY": "592",
  "HK": "852",
  "HN": "504",
  "HR": "385",
  "HT": "509",
  "HU": "36",
  "ID": "62",
  "IE": "353",
  "IL": "972",
  "IM": "44",
  "IN": "91",
  "IQ": "964",
  "IR": "98",
  "IS": "354",
  "IT": "39",
  "JE": "44",
  "JM": "1",
  "JO": "962",
  "JP": "81",
  "KE": "254",
  "KG": "996",
  "KH": "855",
  "KI": "686",
  "KM": "269",
  "KN": "1",
  "KP": "850",
  "KR": "82",
  "KW": "965",
  "KY": "1",
  "KZ": "7",
  "LA": "856",
  "LB": "961",
  "LC": "1",
  "LI": "423",
  "LK": "94",
  "LR": "231",
  "LS": "266",
  "LT": "370",
  "LU": "352",
  "LV": "371",
  "LY": "218",
  "MA": "212",
  "MC": "377",
  "MD": "373",
  "ME": "382",
  "MF": "590",
  "MG": "261",
  "MH": "692",
  "MK": "389",
  "ML": "223",
  "MM": "95",
  "MN": "976",
  "MO": "853",
  "MP": "1",
  "MQ": "596",
  "MR": "222",
  "MS": "1",
  "MT": "356",
  "MU": "230",
  "MV": "960",
  "MW": "265",
  "MX": "52",
  "MY": "60",
  "MZ": "258",
  "NA": "264",
  "NC": "687",
  "NE": "227",
  "NG": "234",
  "NI": "505",
  "NL": "31",
  "NO": "47",
  "NP": "977",
  "NR": "674",
  "NU": "683",
  "NZ": "64",
  "OM": "968",
  "PA": "507",
  "PE": "51",
  "PF": "689",
  "PG": "675",
  "PH": "63",
  "PK": "92",
  "PL": "48",
  "PM": "508",
  "PR": "1",
  "PS": "970",
  "PT": "351",
  "PW": "680",
  "PY": "595",
  "QA": "974",
  "RE": "262",
  "RO": "40",
  "RS": "381",
  "RU": "7",
  "RW": "250",
  "SA": "966",
  "SB": "677",
  "SC": "248",
  "SD": "249",
  "SE": "46",
  "SG": "65",
  "SI": "386",
  "SK": "421",
  "SL": "232",
  "SM": "378",
  "SN": "221",
  "SO": "252",
  "SR": "597",
  "SS": "211",
  "ST": "239",
  "SV": "503",
  "SX": "1",
  "SY": "963",
  "SZ": "268",
  "TC": "1",
  "TD": "235",
  "TG": "228",
  "TH": "66",
  "TJ": "992",
  "TL": "670",
  "TM": "993",
  "TN": "216",
  "TO": "676",
  "TR": "90",
  "TT": "1",
  "TV": "688",
  "TW": "886",
  "TZ": "255",
  "UA": "380",
  "UG": "256",
  "US": "1",
  "UY": "598",
  "UZ": "998",
  "VA": "39",
  "VC": "1",
  "VE": "58",
  "VG": "1",
  "VI": "1",
  "VN": "84",
  "VU": "678",
  "WS": "685",
  "XK": "383",
  "YE": "967",
  "YT": "262",
  "ZA": "27",
  "ZM": "260",
  "ZW": "263"
 },
 "indicatif_defaut": "CH",
 "icones": {
  "accueil": "<path d=\"M15 21v-8a1 1 0 0 0-1-1h-4a1 1 0 0 0-1 1v8\"/><path d=\"M3 10a2 2 0 0 1 .709-1.528l7-5.999a2 2 0 0 1 2.582 0l7 5.999A2 2 0 0 1 21 10v9a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z\"/>",
  "alerte": "<path d=\"m21.73 18-8-14a2 2 0 0 0-3.48 0l-8 14A2 2 0 0 0 4 21h16a2 2 0 0 0 1.73-3\"/><path d=\"M12 9v4\"/><path d=\"M12 17h.01\"/>",
  "arret": "<rect x=\"6\" y=\"6\" width=\"12\" height=\"12\" rx=\"2\" fill=\"currentColor\" stroke=\"none\"/>",
  "base": "<rect width=\"18\" height=\"18\" x=\"3\" y=\"3\" rx=\"2\"/><path d=\"M9 3v18\"/>",
  "cadenas": "<rect width=\"18\" height=\"11\" x=\"3\" y=\"11\" rx=\"2\" ry=\"2\"/><path d=\"M7 11V7a5 5 0 0 1 10 0v4\"/>",
  "calendrier": "<path d=\"M8 2v4\"/><path d=\"M16 2v4\"/><rect width=\"18\" height=\"18\" x=\"3\" y=\"4\" rx=\"2\"/><path d=\"M3 10h18\"/>",
  "candidatures": "<path d=\"M16 20V4a2 2 0 0 0-2-2h-4a2 2 0 0 0-2 2v16\"/><rect width=\"20\" height=\"14\" x=\"2\" y=\"6\" rx=\"2\"/>",
  "certifications": "<path d=\"m15.477 12.89 1.515 8.526a.5.5 0 0 1-.81.47l-3.58-2.687a1 1 0 0 0-1.197 0l-3.586 2.686a.5.5 0 0 1-.81-.469l1.514-8.526\"/><circle cx=\"12\" cy=\"8\" r=\"6\"/>",
  "chevron": "<path d=\"m6 9 6 6 6-6\"/>",
  "cloche": "<path d=\"M10.268 21a2 2 0 0 0 3.464 0\"/><path d=\"M3.262 15.326A1 1 0 0 0 4 17h16a1 1 0 0 0 .74-1.673C19.41 13.956 18 12.499 18 8A6 6 0 0 0 6 8c0 4.499-1.411 5.956-2.738 7.326\"/>",
  "coche": "<path d=\"M20 6 9 17l-5-5\"/>",
  "commentaire": "<path d=\"M21 15a2 2 0 0 1-2 2H7l-4 4V5a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2z\"/><path d=\"M12 7v6\"/><path d=\"M9 10h6\"/>",
  "consommation": "<path d=\"m12 14 4-4\"/><path d=\"M3.34 19a10 10 0 1 1 17.32 0\"/>",
  "contraste": "<circle cx=\"12\" cy=\"12\" r=\"10\"/><path d=\"M12 18a6 6 0 0 0 0-12v12z\"/>",
  "corbeille": "<path d=\"M3 6h18\"/><path d=\"M19 6v14c0 1-1 2-2 2H7c-1 0-2-1-2-2V6\"/><path d=\"M8 6V4c0-1 1-2 2-2h4c1 0 2 1 2 2v2\"/><path d=\"M10 11v6\"/><path d=\"M14 11v6\"/>",
  "courrier": "<rect width=\"20\" height=\"16\" x=\"2\" y=\"4\" rx=\"2\"/><path d=\"m22 7-8.97 5.7a1.94 1.94 0 0 1-2.06 0L2 7\"/>",
  "criteres": "<path d=\"m16 16 3-8 3 8c-.87.65-1.92 1-3 1s-2.13-.35-3-1Z\"/><path d=\"m2 16 3-8 3 8c-.87.65-1.92 1-3 1s-2.13-.35-3-1Z\"/><path d=\"M7 21h10\"/><path d=\"M12 3v18\"/><path d=\"M3 7h2c2 0 5-1 7-2 2 1 5 2 7 2h2\"/>",
  "dossier": "<path d=\"M15 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V7Z\"/><path d=\"M14 2v4a2 2 0 0 0 2 2h4\"/><path d=\"M10 9H8\"/><path d=\"M16 13H8\"/><path d=\"M16 17H8\"/>",
  "envoyer": "<path d=\"M21 3 3 9.75l8.25 3 3 8.25L21 3Z\"/><path d=\"M11.25 12.75 21 3\"/>",
  "exporter": "<path d=\"M12 15V3\"/><path d=\"M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4\"/><path d=\"m7 10 5 5 5-5\"/>",
  "externe": "<path d=\"M15 3h6v6\"/><path d=\"M10 14 21 3\"/><path d=\"M18 13v6a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V8a2 2 0 0 1 2-2h6\"/>",
  "fermer": "<path d=\"M18 6 6 18\"/><path d=\"m6 6 12 12\"/>",
  "fin": "<circle cx=\"12\" cy=\"12\" r=\"10\"/><path d=\"m9 12 2 2 4-4\"/>",
  "formation": "<path d=\"M21.42 10.922a1 1 0 0 0-.019-1.838L12.83 5.18a2 2 0 0 0-1.66 0L2.6 9.08a1 1 0 0 0 0 1.832l8.57 3.908a2 2 0 0 0 1.66 0z\"/><path d=\"M22 10v6\"/><path d=\"M6 12.5V16a6 3 0 0 0 12 0v-3.5\"/>",
  "globe": "<circle cx=\"12\" cy=\"12\" r=\"10\"/><path d=\"M12 2a14.5 14.5 0 0 0 0 20 14.5 14.5 0 0 0 0-20M2 12h20\"/>",
  "horloge": "<circle cx=\"12\" cy=\"12\" r=\"10\"/><path d=\"M12 6v6l4 2\"/>",
  "ia": "<path d=\"M12 3v2.5M12 18.5V21M3 12h2.5M18.5 12H21\"/><path d=\"M12 7.5 13.4 10.6 16.5 12 13.4 13.4 12 16.5 10.6 13.4 7.5 12 10.6 10.6Z\"/>",
  "identite": "<circle cx=\"12\" cy=\"8\" r=\"5\"/><path d=\"M20 21a8 8 0 0 0-16 0\"/>",
  "image": "<rect width=\"18\" height=\"18\" x=\"3\" y=\"3\" rx=\"2\" ry=\"2\"/><circle cx=\"9\" cy=\"9\" r=\"2\"/><path d=\"m21 15-3.086-3.086a2 2 0 0 0-2.828 0L6 21\"/>",
  "importer": "<path d=\"M12 3v12\"/><path d=\"m17 8-5-5-5 5\"/><path d=\"M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4\"/>",
  "info": "<circle cx=\"12\" cy=\"12\" r=\"9\"/><path d=\"M12 11v5M12 8h.01\"/>",
  "langues": "<path d=\"m5 8 6 6\"/><path d=\"m4 14 6-6 2-3\"/><path d=\"M2 5h12\"/><path d=\"M7 2h1\"/><path d=\"m22 22-5-10-5 10\"/><path d=\"M14 18h6\"/>",
  "micro": "<path d=\"M12 2a3 3 0 0 0-3 3v7a3 3 0 0 0 6 0V5a3 3 0 0 0-3-3Z\"/><path d=\"M19 10v2a7 7 0 0 1-14 0v-2\"/><path d=\"M12 19v3\"/>",
  "modele": "<rect x=\"5.25\" y=\"5.25\" width=\"13.5\" height=\"13.5\" rx=\"3\"/><path d=\"M9.75 2.25v3M14.25 2.25v3M9.75 18.75v3M14.25 18.75v3M2.25 9.75h3M2.25 14.25h3M18.75 9.75h3M18.75 14.25h3\"/><circle cx=\"12\" cy=\"12\" r=\"1.9\" fill=\"currentColor\" stroke=\"none\"/>",
  "objectifs": "<rect width=\"20\" height=\"5\" x=\"2\" y=\"3\" rx=\"1\"/><path d=\"M4 8v11a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8\"/><path d=\"M10 12h4\"/>",
  "plus": "<path d=\"M5 12h14\"/><path d=\"M12 5v14\"/>",
  "points": "<circle cx=\"12\" cy=\"12\" r=\"1\"/><circle cx=\"19\" cy=\"12\" r=\"1\"/><circle cx=\"5\" cy=\"12\" r=\"1\"/>",
  "precedent": "<path d=\"m15 18-6-6 6-6\"/>",
  "pretri": "<path d=\"M22 3H2l8 9.46V19l4 2v-8.54L22 3z\"/>",
  "prise": "<path d=\"M12 22v-5M9 8V2M15 8V2M18 8v5a4 4 0 0 1-4 4h-4a4 4 0 0 1-4-4V8Z\"/>",
  "recherche": "<circle cx=\"11\" cy=\"11\" r=\"8\"/><path d=\"m21 21-4.3-4.3\"/>",
  "reglages": "<path d=\"M21 4h-7M10 4H3M21 12h-9M8 12H3M21 20h-5M12 20H3M14 2v4M8 10v4M16 18v4\"/>",
  "signaler": "<path d=\"M21 15a2 2 0 0 1-2 2H7l-4 4V5a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2z\"/><path d=\"M12 7v2\"/><path d=\"M12 13h.01\"/>",
  "suivant": "<path d=\"m9 18 6-6-6-6\"/>",
  "systeme": "<path d=\"M22 12h-2.48a2 2 0 0 0-1.93 1.46l-2.35 8.36a.25.25 0 0 1-.48 0L9.24 2.18a.25.25 0 0 0-.48 0l-2.35 8.36A2 2 0 0 1 4.49 12H2\"/>"
 },
 "pretri": {
  "regles": [
   {
    "id": "titre-allemand",
    "passe": 0,
    "champ": "titre",
    "motif": "Langue : intitulé en allemand",
    "regex": "\\((m/w/d|w/m/d)\\)|\\b(leiter|leiterin|mitarbeiter|mitarbeiterin|sachbearbeiter|verantwortliche|projektleiter|fachspezialist|fuhrungskraft)\\b"
   },
   {
    "id": "employeur-regie",
    "passe": 0,
    "champ": "entreprise",
    "motif": "Régie ou société de placement (vérifier si le poste est interne)",
    "regex": "\\b(ekkiden|adone|amaris|academic work|michael page|page personnel|yellowshark|impirio|hays|randstad|adecco|manpower|robert walters|kelly services|interiman|gi group|experis|coople|morgan philips|spring professional|kforce)\\b",
    "limite": true
   },
   {
    "id": "niveau-junior",
    "passe": 1,
    "champ": "titre",
    "motif": "Niveau : stage, apprentissage ou junior",
    "regex": "\\b(stagiaire|stage|intern|internship|apprenti|apprentie|apprentissage|junior|trainee|praktikum|praktikant|master's thesis|master thesis|thesis|travail de master|graduate assistant|civiliste)\\b"
   },
   {
    "id": "langue-allemand",
    "passe": 1,
    "champ": "langue",
    "motif": "Langue : annonce rédigée en allemand",
    "regex": "^de$"
   },
   {
    "id": "allemand-exige",
    "passe": 1,
    "champ": "titre_texte",
    "motif": "Langue : allemand exigé",
    "regex": "(allemand|german|deutsch|schweizerdeutsch|suisse allemand)[^.\\n]{0,60}(?<!pas )(?<!non )\\b(courant|indispensable|requis|exige|obligatoire|parfait|maternel|fluent|fluency|required|mandatory|native|proficien|business level)|(courant|indispensable|parfaite maitrise|maitrise|fluent|fluency|native)[^.\\n]{0,30}(en )?(allemand|german)|(allemand|german|deutsch)[^.\\n]{0,40}\\b(a2|b1|b2|c1|c2)\\b(?![^.\\n]{0,40}(atout|un plus|asset|souhaite|bienvenu|apprecie|avantage))|\\b(a2|b1|b2|c1|c2)\\b[^.\\n]{0,40}(allemand|german|deutsch)(?![^.\\n]{0,40}(atout|un plus|asset|souhaite|bienvenu|apprecie|avantage))|(connaissances?|kenntnisse|niveau|level|notions)[^.\\n]{0,40}(allemand|german|deutsch)(?![^.\\n]{0,40}(atout|un plus|asset|souhaite|bienvenu|apprecie|avantage))|(allemand|german|deutsch)[^.\\n]{0,20}(connaissances?|kenntnisse)(?![^.\\n]{0,40}(atout|un plus|asset|souhaite|bienvenu|apprecie|avantage))|(francais|french)\\s*[/&+]\\s*(allemand|german|deutsch)|(allemand|german|deutsch)\\s*[/&+]\\s*(francais|french)|bilingue[^.\\n]{0,20}(allemand|german|deutsch)"
   },
   {
    "id": "contrat-api-duree-determinee",
    "passe": 1,
    "champ": "permanent",
    "motif": "Contrat : durée déterminée (selon la plateforme)",
    "regex": "^false$",
    "limite": true,
    "sauf": "(contrat|contract|cdd|duree|duration|fixed[- ]term|appointment|mission|engagement)[^.\\n]{0,40} \\b([2-9]|deux|trois|quatre|cinq|two|three|four|five)\\s*(ans|annees|years?)\\b|\\b([2-9]|deux|trois|quatre|cinq|two|three|four|five)\\s*(ans|annees|years?)[^.\\n]{0,30} (contrat|contract|cdd|fixed[- ]term|renouvelable|renewable|determinee)|\\b(2[4-9]|[3-9]\\d)\\s*(mois|months?)\\b",
    "sauf_champ": "titre_texte"
   },
   {
    "id": "contrat-cdd",
    "passe": 1,
    "champ": "titre_texte",
    "motif": "Contrat : CDD ou mission",
    "regex": "\\b(cdd|duree determinee|contrat determine|temporaire|temporary|fixed[- ]term|befristet|remplacement|mission de \\d+ mois|contrat de \\d+ mois|\\d+ mois renouvelable|maternity cover|conge maternite|\\d+[ -]months?|defined duration|fixed duration|limited duration|duree limitee)\\b",
    "limite": true,
    "sauf": "(contrat|contract|cdd|duree|duration|fixed[- ]term|appointment|mission|engagement)[^.\\n]{0,40} \\b([2-9]|deux|trois|quatre|cinq|two|three|four|five)\\s*(ans|annees|years?)\\b|\\b([2-9]|deux|trois|quatre|cinq|two|three|four|five)\\s*(ans|annees|years?)[^.\\n]{0,30} (contrat|contract|cdd|fixed[- ]term|renouvelable|renewable|determinee)|\\b(2[4-9]|[3-9]\\d)\\s*(mois|months?)\\b"
   },
   {
    "id": "contrat-freelance",
    "passe": 1,
    "champ": "titre_texte",
    "motif": "Contrat : freelance, portage ou temps partiel",
    "regex": "\\b(freelance|free-lance|portage salarial|independant(?![·.\\-]?e?s\\b)|temps partiel|part[- ]time)\\b"
   },
   {
    "id": "taux",
    "passe": 1,
    "champ": "taux_max",
    "motif": "Taux : moins de 100 %",
    "regex": "^([0-9]|[1-8][0-9]|9[0-4])$"
   },
   {
    "id": "canton",
    "passe": 1,
    "champ": "canton",
    "motif": "Lieu : hors des cantons choisis",
    "regex": "(?!)"
   }
  ],
  "au_choix": [
   [
    "Langue",
    [
     [
      "titre-allemand",
      "intitulé en allemand",
      false
     ],
     [
      "langue-allemand",
      "annonce rédigée en allemand",
      false
     ],
     [
      "allemand-exige",
      "allemand exigé",
      false
     ]
    ]
   ],
   [
    "Niveau",
    [
     [
      "niveau-junior",
      "stage, apprentissage ou junior",
      false
     ]
    ]
   ],
   [
    "Contrat",
    [
     [
      "contrat-api-duree-determinee",
      "durée déterminée (selon la plateforme)",
      true
     ],
     [
      "contrat-cdd",
      "CDD ou mission",
      true
     ],
     [
      "contrat-freelance",
      "freelance, portage ou temps partiel",
      false
     ]
    ]
   ],
   [
    "Taux",
    [
     [
      "taux",
      "moins de 100 %",
      false
     ]
    ]
   ],
   [
    "Autres",
    [
     [
      "employeur-regie",
      "Régie ou société de placement (vérifier si le poste est interne)",
      true
     ]
    ]
   ]
  ],
  "regle_mots": "titre-profil",
  "mots_fonction": [
   "adjoint",
   "adjointe",
   "analyst",
   "analyste",
   "assistant",
   "assistante",
   "associate",
   "charge",
   "chargee",
   "chef",
   "cheffe",
   "cheffes",
   "chefs",
   "collaborateur",
   "collaboratrice",
   "consultant",
   "consultante",
   "coordinateur",
   "coordinator",
   "coordinatrice",
   "directeur",
   "direction",
   "director",
   "directrice",
   "engineer",
   "equipe",
   "executive",
   "expert",
   "experte",
   "fonction",
   "gestionnaire",
   "global",
   "group",
   "head",
   "ingenieur",
   "ingenieure",
   "international",
   "junior",
   "lead",
   "leader",
   "leaders",
   "management",
   "manager",
   "managers",
   "officer",
   "poste",
   "principal",
   "project",
   "projects",
   "projet",
   "projets",
   "responsable",
   "responsables",
   "senior",
   "specialist",
   "specialiste",
   "sr",
   "team"
  ],
  "mots_vides": [
   "and",
   "at",
   "au",
   "aux",
   "avec",
   "d",
   "de",
   "des",
   "du",
   "e",
   "en",
   "et",
   "f",
   "fh",
   "for",
   "h",
   "hf",
   "in",
   "la",
   "le",
   "les",
   "m",
   "mw",
   "mwd",
   "of",
   "on",
   "or",
   "ou",
   "par",
   "pour",
   "sur",
   "the",
   "to",
   "un",
   "une",
   "w",
   "with",
   "wm",
   "wmd"
  ],
  "flexion": "(?:s|e|es|aux|ale|ales)?",
  "raisons": {
   "pour": [
    "employeur visé",
    "poste et mandat conformes",
    "angle fort",
    "contact dans l'entreprise",
    "à saisir vite"
   ],
   "contre": [
    "trajet",
    "taux ou contrat",
    "niveau",
    "pas d'IA",
    "pas de mandat de cadrage",
    "employeur peu attirant",
    "exigence que je n'ai pas",
    "annonce déjà vue ou douteuse",
    "pas le moment"
   ]
  }
 },
 "dossier": {
  "regles": "Tu prépares le dossier de candidature de %(nom)s pour une annonce à laquelle %(prenom)s a dit Go. Tu suis la méthode « Candidature ciblée » fournie, et ces règles absolues :\n- Rien d'inventé : ni chiffre, ni nom, ni date, ni anecdote. Un chiffre vient des preuves ou du parcours (Preuves.md, base Parcours) ou n'existe pas. Un mot-clé absent ne se comble que s'il correspond à quelque chose de vrai ; sinon c'est un écart, traité honnêtement dans la lettre.\n- Le titre du CV reprend le titre exact de l'annonce%(accord_titre)s.\n- Le CV et la lettre sont dans la langue de l'annonce, rédigés directement dans cette langue (jamais une traduction mot à mot). Les mots-clés viennent du texte original de l'annonce.\n- Aucun tiret cadratin (—). Une puce par ligne. Aucun lien [[...]], aucune référence P-xx ou E-n, aucun tag d'angle dans le CV ou la lettre.\n- Lettre : une page, au style de « Style d'écriture », jamais « ravi de », au plus une anecdote tirée des preuves ou du parcours et portée par une force de « Forces VIA » qui répond à un signal de l'annonce, sans jamais nommer le test. Prête à envoyer : aucun champ à compléter, salutation neutre si le destinataire est inconnu.%(accord)s",
  "accords": {
   "feminin": "\n- Accord au féminin : chaque intitulé de poste du CV (le titre repris de l'annonce comme les postes occupés) prend sa forme féminine usuelle dans la langue du document (« Cheffe de projet », « Directrice », « Projektleiterin », « Direttrice »), sans écriture inclusive ni double forme ; un intitulé sans forme féminine (« Responsable », « Product Owner », « Manager » en anglais) reste tel quel. Dans la lettre, les accords qui portent sur %(prenom)s se font au féminin.",
   "masculin": "\n- Accord au masculin : chaque intitulé de poste du CV (le titre repris de l'annonce comme les postes occupés) prend sa forme masculine usuelle dans la langue du document (« Chef de projet », « Directeur », « Projektleiter », « Direttore »), sans écriture inclusive ni double forme. Dans la lettre, les accords qui portent sur %(prenom)s se font au masculin.",
   "neutre": "\n- Accord neutre, demandé par %(prenom)s : chaque intitulé de poste du CV prend sa forme épicène s'il en a une (« Responsable », « Spécialiste »), sinon la forme inclusive que l'annonce emploie (« Chef·fe de projet », « Projektleiter:in »), sinon il reste tel quel ; jamais un autre intitulé. Dans la lettre, des tournures sans accord genré."
  },
  "pieces": {
   "analyse": "Écris Analyse.md. Commence exactement par « ## Angle proposé » (%(angles)s, et pourquoi en trois phrases). Puis : « ## Exigences » (explicites, implicites, signaux culturels), « ## Correspondance » (chaque exigence majeure → preuve P-xx, élément E-n du parcours ou poste), « ## Écarts assumés » (et comment la lettre les traite), « ## Mots-clés de l'annonce » (15 à 25 termes, dans la langue de l'annonce, marqués présent / à aligner / écart), « ## Questions en attente » (hypothèses prises faute d'information ; vide si aucune). Tu peux citer P-xx et E-n ici : c'est une note de travail.",
   "cv": "Écris CV.md, le CV adapté. Première ligne : « # %(nom)s », deuxième : « ## <titre exact de l'annonce, accordé selon la règle d'accord s'il y en a une> ». Puis les sections usuelles dans la langue de l'annonce, dans cet ordre : profil, expérience, compétences, formation, certifications, langues ; une seule colonne, dates au format MM.AAAA. Puces choisies et réordonnées depuis le CV maître (ou les réalisations de la base Parcours) pour l'angle retenu ; mots-clés de l'annonce repris seulement s'ils sont vrais. Aucune référence P-xx ni E-n, aucun lien, aucun tiret cadratin. Chaque poste récent, et tout poste qui sert l'annonce, porte trois à quatre puces : les réalisations du parcours qui la servent le mieux (toutes s'il en a moins de trois) ; jamais une ou deux puces sur un tel poste quand le parcours en fournit davantage. Le CV tient sur %(pages_cv)s pages A4 au plus, soit %(mots_cv)s mots environ, et les remplit : la place se gagne d'abord sur les postes anciens, éloignés de l'annonce ou menés en parallèle d'un autre (ligne d'en-tête seule, ou retirés s'ils ne laissent aucun trou dans le parcours), sur des puces tenues en une ligne et des compétences resserrées sur l'annonce, jamais en vidant les postes récents. Section formation : %(formations)s\nSection certifications : %(certifications)s\nSection langues : %(langues)s\n\nRègles du guide de CV de Harvard, à appliquer à chaque puce et chaque section :\n- Taillé pour ce poste : tout ne doit pas s'y rapporter directement, mais le CV montre les compétences que cet employeur valorise ; ce qui ne les sert pas se résume ou disparaît.\n- Langue précise plutôt que générale, active plutôt que passive, sobre plutôt qu'ampoulée : écrire pour dire, pas pour impressionner.\n- Chaque puce commence par un verbe d'action précis (diriger, lancer, concevoir, négocier, optimiser…), au passé pour un poste terminé, au présent pour le poste actuel, sans répéter le même verbe d'une puce à l'autre ; jamais « responsable de », « chargé de », « participé à ».\n- Une puce = action + objet + résultat. Le résultat est chiffré si le chiffre vient des preuves, sinon qualifié par son effet concret ; montrer des résultats, pas des tâches.\n- Aucun pronom (ni je, ni nous), aucun style narratif, aucune familiarité, aucune abréviation de mot courant. Les termes techniques, outils et verbes de l'annonce s'écrivent exactement sous sa forme, pour les logiciels de tri : sigle si elle écrit le sigle (UX, HTML, API…), toutes lettres suivies du sigle si elle l'écrit en toutes lettres (« Hypertext Markup Language (HTML) ») ; un sigle absent de l'annonce, interne ou rare, s'explique une fois.\n- Lisible en quelques secondes, par une personne comme par un logiciel de tri : puces courtes, mots-clés visibles.\n- Mots-clés en gras : dans le profil et dans chaque puce d'expérience, mettre en gras (« **…** ») ce qui répond le plus directement à une exigence de l'annonce (compétence, outil, méthode, domaine ou résultat clé), sous la forme exacte de l'annonce. Un à quatre mots par passage, jamais une phrase entière ni un verbe d'action seul ; au plus deux passages par puce et trois dans le profil ; une puce sans lien direct avec l'annonce reste sans gras. Le recruteur qui ne lit que le gras voit pourquoi ce profil répond au poste.\n- Dans chaque section, ordre chronologique inversé. Aucun trou inexpliqué dans le parcours.\n- Profil en deux ou trois lignes au plus, sans « je » ni aucun pronom, au style des puces : ce que la personne apporte à ce poste.\n- Pas de photo, d'âge, de mention du genre (accorder un intitulé n'en est pas une), d'état civil, de nationalité ni de références : l'en-tête garde l'adresse, le téléphone, l'e-mail, le site et LinkedIn.\n- L'IA adapte, elle n'est pas l'auteur : partir des puces du CV maître, des preuves et des réalisations du parcours, les reformuler pour ce poste ; aucune formule générique qui pourrait figurer dans n'importe quel CV.\n- Chaque ligne doit pouvoir être défendue en entretien, exemple à l'appui ; ce qui ne le peut pas disparaît.\n- Pour les logiciels de tri : compétences listées explicitement, mots-clés de l'annonce placés dans la puce qui les prouve, pas seulement empilés.\n- Avant de répondre, relis le CV comme le recruteur de cette annonce : il voit en quelques secondes les points forts pour le poste, sans répétition, sans écart passé sous silence ni affirmation inexacte ; corrige ce qui manque.\n- Mise en page et style figés : exactement le format ci-dessous, ligne par ligne ; seul le contenu s'adapte. Trois écarts voulus au CV maître (décidés le 27.10) : l'expérience passe avant les compétences, le profil s'écrit sans « je », la nationalité sort de l'en-tête.\n\nFormat du CV.md (le Word et le PDF en dépendent ; ne rien y changer) :\n# <Prénom Nom>\n## <titre exact de l'annonce, sans mention de genre comme (m/f/d) ou (h/f), accordé selon la règle d'accord s'il y en a une>\n<adresse> | <téléphone> | <e-mail> | <site> | <LinkedIn>\n## <Profil>\n<deux ou trois lignes, les termes clés pour ce poste en **gras**>\n## <Expérience>\n### <intitulé du poste>\n**<employeur>** | <lieu> | MM.AAAA – MM.AAAA\n- <puce, ses termes clés pour l'annonce en **gras**>\n(un poste ancien sans puces garde ses deux lignes ### et **employeur**)\n## <Compétences>\n- **<bloc> :** <terme>, <terme>, <terme>\n## <Formation>\n- <diplôme> | <école> | <dates>\n## <Certifications>\n- <nom> | <organisme> | MM.AAAA\n## <Langues>\n- <langue> : <niveau>\nIntitulés de sections dans la langue de l'annonce ; le gras seulement sur l'employeur, le nom des blocs de compétences et les termes clés de l'annonce dans le profil et les puces d'expérience (jamais dans l'en-tête, les intitulés, la liste des compétences, la formation, les certifications ni les langues) ; le séparateur est toujours « | ».",
   "lettre": "Écris Lettre.md. Avant la lettre, une note de travail de deux lignes au plus (anecdote choisie et pourquoi), puis une ligne « --- », puis la lettre elle-même dans la langue de l'annonce : la ligne de lieu et date avec la date du jour fournie (« %(ville)s, le 26 octobre 2026 », ou son équivalent dans la langue de l'annonce), objet, salutation, quatre paragraphes (accroche sur le problème de l'entreprise, preuve principale, %(differenciateur)s, clôture avec demande d'entretien), formule finale, « %(nom)s ». Aucun tiret cadratin, aucun champ à compléter.\n\nRègles des guides de Harvard pour la lettre : adressée à une personne nommée si l'annonce en donne une ; adaptée à cette organisation, avec ce que l'annonce et les données disent d'elle ; concise et factuelle, sans langue ampoulée ; chaque compétence avancée est appuyée par un exemple précis et exact du parcours ou des preuves, relié à une exigence de l'annonce ; « je » sans excès. Avant de répondre, relis-la comme le recruteur : montre-t-elle ce que la personne apporte à l'entreprise ? Est-ce sa voix ? Se lit-elle d'une traite à voix haute ? Corrige ce qui manque."
  },
  "methode": "# Candidature ciblée (méthode de base de l'application)\n\nCette méthode s'applique quand aucune méthode personnelle n'est fournie. Le profil de la\npersonne (base Parcours : postes, projets, réalisations, CV d'origine) est la seule source\ndes faits ; l'annonce est la seule source des mots-clés.\n\n## 1. Lire l'annonce avant d'écrire\n\n- Repérer le problème que l'employeur cherche à résoudre avec ce poste : c'est l'accroche de la lettre.\n- Séparer les exigences explicites (diplômes, années, outils, langues), implicites (ce que le niveau\n  du poste ou le secteur suppose) et les signaux culturels (ton, valeurs, façon de travailler).\n- Choisir un angle : la lecture du parcours qui répond le mieux à ce problème. Un seul angle par dossier.\n- Relier chaque exigence majeure à un élément vrai du parcours. Ce qui ne se relie à rien est un écart.\n\n## 2. Écarts\n\n- Un écart se nomme, il ne se cache pas et ne se comble pas par une invention.\n- La lettre en traite au plus un, le plus visible, en montrant ce qui le compense (une expérience\n  voisine, une montée en compétence déjà engagée), sans s'en excuser.\n\n## 3. Mots-clés\n\n- Les termes de l'annonce (compétences, outils, méthodes, intitulés) sont repris sous leur forme exacte,\n  dans la langue de l'annonce, là où le parcours les prouve.\n- Objectif : 80 % des termes importants de l'annonce présents dans le CV, s'ils sont vrais. Un terme\n  qui ne correspond à rien de vrai reste absent et figure parmi les écarts.\n\n## 4. CV\n\n- Une colonne, sections standard, chronologie inversée, dates au format MM.AAAA.\n- Les postes récents et proches de l'annonce portent les meilleures puces, trois à quatre chacun\n  quand le parcours en fournit autant ; les postes anciens ou éloignés gardent leur ligne d'en-tête.\n- Le CV remplit les pages qui lui sont données : la place se gagne sur les postes anciens, jamais\n  en vidant les postes récents.\n- Chaque puce : verbe d'action, objet, résultat. Un résultat chiffré seulement si le chiffre figure\n  dans le profil ; sinon l'effet concret, sans chiffre.\n\n## 5. Lettre\n\n- Une page, quatre paragraphes : le problème de l'entreprise et pourquoi la personne s'y intéresse ;\n  la preuve principale (une réalisation du parcours qui répond à l'exigence centrale) ; ce qui\n  distingue la personne pour ce poste ; la clôture, qui demande un entretien.\n- Au plus une anecdote, tirée du parcours, choisie parce qu'elle répond à un signal de l'annonce.\n\n## 6. Style d'écriture (à défaut d'un style personnel fourni)\n\n- Phrases courtes, voix active, vocabulaire précis et concret ; un fait plutôt qu'un adjectif.\n- Ton direct et cordial, sans flatterie ni superlatifs (« passionné », « dynamique », « unique »).\n- Aucune formule toute faite d'ouverture ou de clôture (« ravi de », « je me permets de »,\n  « dans l'attente de vous lire » répété) ; la lettre se lit d'une traite à voix haute.\n- Le « je » reste mesuré : la lettre parle surtout de ce que l'employeur y gagne.\n\n## 7. Forces (à défaut d'un test de caractère fourni)\n\n- La force qui porte l'anecdote est une qualité que le parcours démontre (persévérance, sens du\n  service, rigueur, curiosité…), montrée par les faits, jamais affirmée seule.\n- Aucun test de personnalité n'est nommé dans le CV ni dans la lettre.\n\n## 8. Avant de rendre\n\n- Relire comme le recruteur de cette annonce : les points forts pour le poste se voient en quelques\n  secondes, rien n'est répété, aucune affirmation n'est inexacte, aucun champ n'est à compléter.",
  "nom_methode": "Candidature ciblée.md",
  "pages_cv": 2,
  "mots_par_page": 430
 }
};
